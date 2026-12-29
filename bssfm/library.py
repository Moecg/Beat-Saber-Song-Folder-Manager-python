"""Read unpacked maps without touching game files or requiring a running game."""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

Progress = Callable[[str], None]


def quiet(_text: str) -> None:
    pass


def path_key(path: Path) -> str:
    try:
        path = path.resolve()
    except (OSError, RuntimeError):
        path = path.absolute()
    return os.path.normpath(str(path)).casefold()


def unique_title(title: str, existing: Iterable[str]) -> str:
    taken = {name.strip().casefold() for name in existing}
    taken.add("example")  # SongCore ignores the sample entry.
    base = title.strip() or "未命名曲包"
    value = base
    index = 2
    while value.casefold() in taken:
        value = f"{base} ({index})"
        index += 1
    return value


@dataclass(frozen=True, slots=True)
class Song:
    folder: Path
    title: str
    artist: str
    mapper: str
    digest: str
    warning: str = ""
    # Track the files seen during browsing without reading the beatmap bodies.
    files: tuple = ()


@dataclass(slots=True)
class Scan:
    songs: list[Song] = field(default_factory=list)
    issues: list[tuple[Path, str]] = field(default_factory=list)
    archives: int = 0


@dataclass(eq=False, slots=True)
class Pack:
    name: str
    path: Path
    mode: int = 2
    wip: bool = False
    cache_zips: bool = False
    cover: Path | None = None
    auto_cover: bool = True
    # Original element with any extra SongCore options. Never mutate it in place.
    source_xml: str | None = None
    scan: Scan | None = None
    # Auto covers have no manual cover path. Keep the actual XML path for cleanup.
    saved_auto_cover: Path | None = None

    @property
    def cover_file(self) -> Path | None:
        return self.saved_auto_cover if self.auto_cover else self.cover


def is_link(path: Path) -> bool:
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def _subdirs(root: Path) -> list[Path]:
    return sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name.casefold())


def _has_info(folder: Path) -> bool:
    if os.name == "nt":
        return (folder / "Info.dat").is_file() or (folder / "info.json").is_file()
    return any(p.name.casefold() in {"info.dat", "info.json"} and p.is_file()
               for p in folder.iterdir())


def suggest_folders(path: Path) -> list[Path]:
    """Accept a map, a pack, or the parent of several packs. Never walk a whole disk."""
    path = path.absolute()
    if path.is_file() and path.name.casefold() in {"info.dat", "info.json"}:
        path = path.parent
    if not path.is_dir():
        raise ValueError(f"请添加已解压的曲包目录\n{path}")
    if _has_info(path):
        return [path.parent]
    children = _subdirs(path)
    if any(_has_info(child) for child in children):
        return [path]
    if any(p.is_file() and p.suffix.lower() == ".zip" for p in path.iterdir()):
        return [path]
    matches = []
    for child in children:
        try:
            if any(_has_info(item) for item in _subdirs(child)):
                matches.append(child)
        except OSError:
            continue
    return matches or [path]


def _list(value: object, field_name: str) -> list[dict]:
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise ValueError(f"{field_name} 格式不正确")
    return value


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _metadata(data: dict) -> tuple[str, str, str, str, list[tuple[str, bool]]]:
    # Only the metadata and the referenced map data contribute to a SongCore ID.
    files: list[tuple[str, bool]] = []
    if "difficultyBeatmaps" in data:
        song, audio = data.get("song", {}), data.get("audio", {})
        if not isinstance(song, dict) or not isinstance(audio, dict):
            raise ValueError("v4 歌曲信息格式错误")
        title, artist = _text(song.get("title")), _text(song.get("author"))
        audio_file = _text(audio.get("songFilename"))
        files.append((_text(audio.get("audioDataFilename")), False))
        names: list[str] = []
        for diff in _list(data.get("difficultyBeatmaps"), "difficultyBeatmaps"):
            files.append((_text(diff.get("beatmapDataFilename")), True))
            files.append((_text(diff.get("lightshowDataFilename")), False))
            authors = diff.get("beatmapAuthors", {})
            mappers = authors.get("mappers") if isinstance(authors, dict) else None
            if isinstance(mappers, list):
                names.extend(_text(m) for m in mappers if _text(m))
        mapper = ", ".join(dict.fromkeys(names))
    else:
        title, artist = _text(data.get("_songName")), _text(data.get("_songAuthorName"))
        audio_file, mapper = _text(data.get("_songFilename")), _text(data.get("_levelAuthorName"))
        for group in _list(data.get("_difficultyBeatmapSets"), "_difficultyBeatmapSets"):
            for diff in _list(group.get("_difficultyBeatmaps"), "_difficultyBeatmaps"):
                files.append((_text(diff.get("_beatmapFilename")), True))
    if not any(required for _, required in files):
        raise ValueError("没有找到难度谱面")
    return title, artist, mapper, audio_file, files


def read_song(folder: Path, *, with_hash: bool = True) -> Song:
    """Read Info.dat. Only open the referenced beatmaps when an ID is needed."""
    with os.scandir(folder) as listing:
        entries = {e.name.casefold(): e for e in listing if e.is_file()}
    info = entries.get("info.dat")
    if info is None and "info.json" in entries:
        raise ValueError("旧版 info.json，请先转换为 Info.dat")
    if info is None or info.is_symlink():
        raise ValueError("缺少本地 Info.dat")
    if info.stat().st_size > 16 * 1024 * 1024:
        raise ValueError("Info.dat 过大")
    raw = Path(info.path).read_bytes()
    data = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("Info.dat 必须包含 JSON 对象")
    title, artist, mapper, audio, files = _metadata(data)
    digest = hashlib.sha1(raw, usedforsecurity=False) if with_hash else None
    state = []
    for name, entry in entries.items():
        if not entry.is_symlink():
            stat = entry.stat(follow_symlinks=False)
            state.append((name, stat.st_size, stat.st_mtime_ns))
    warnings = []
    if audio and audio.casefold() not in entries:
        warnings.append(f"缺少音频 {audio}")
    for name, required in files:
        if not name and not required:
            continue
        # Restrict map references to ordinary files in this folder, even on POSIX.
        if not name or re.search(r'[/\\:\x00]', name) or name in {".", ".."}:
            raise ValueError(f"无效的谱面文件名 {name!r}")
        item = entries.get(name.casefold())
        if item is None:
            if required:
                raise ValueError(f"缺少难度文件 {name}")
            warnings.append(f"缺少 {name}")
            continue
        if item.is_symlink():
            raise ValueError(f"不读取链接文件 {name}")
        if digest is not None:
            with Path(item.path).open("rb") as stream:
                for chunk in iter(lambda: stream.read(131072), b""):
                    digest.update(chunk)
    return Song(folder, title or folder.name, artist, mapper,
                digest.hexdigest().upper() if digest is not None else "",
                "，".join(dict.fromkeys(warnings)), tuple(sorted(state)))


def scan_pack(root: Path, progress: Progress = quiet, *, with_hash: bool = True) -> Scan:
    result = Scan()
    children = []
    try:
        # Check for interruption even while enumerating a large pack. A click can
        # then take priority before we finish collecting every song directory.
        with os.scandir(root) as entries:
            for index, entry in enumerate(entries):
                if index % 256 == 0:
                    progress(f"正在读取目录  ·  {root.name}")
                if entry.is_dir():
                    children.append(Path(entry.path))
                elif entry.name.casefold().endswith(".zip") and entry.is_file():
                    result.archives += 1
        children.sort(key=lambda p: p.name.casefold())
    except OSError as exc:
        result.issues.append((root, f"无法打开目录，{exc.strerror}"))
        return result
    seen: dict[str, str] = {}
    for i, child in enumerate(children, 1):
        if i == 1 or i % 20 == 0:
            progress(f"扫描 {root.name}  ·  {i} / {len(children)}")
        try:
            if not _has_info(child):
                continue
            song = read_song(child, with_hash=with_hash)
            if with_hash:
                if song.digest in seen:
                    result.issues.append((child, f"与 {seen[song.digest]} 重复，已跳过"))
                    continue
                seen[song.digest] = child.name
            result.songs.append(song)
        except (OSError, ValueError, RecursionError) as exc:
            result.issues.append((child, str(exc)))
    return result
