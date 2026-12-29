"""Playlist and favorites export. Source maps and saves are read-only inputs."""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from .config import retry_windows_move, write_new
from .discovery import CACHE
from .library import Pack, Progress, Scan, Song, is_link, path_key, quiet, read_song, scan_pack

AUTHOR = "BSSFM Python"
UPSTREAM = "https://github.com/WGzeyu/Beat-Saber-Song-Folder-Manager"
CUSTOM_ID = re.compile(r"custom_level_([a-f0-9]{40})(?:_.+)?", re.I)


@dataclass
class ExportReport:
    files: list[Path] = field(default_factory=list)
    total: int = 0
    copied: int = 0
    notes: list[str] = field(default_factory=list)
    scans: dict[Pack, Scan] = field(default_factory=dict)


def safe_name(value: str) -> str:
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip(" .")[:96].rstrip(" .")
    if re.fullmatch(r"(?:CON|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³])(?:\..*)?", value, re.I):
        value = "_" + value
    return value or "Playlist"


def vacant(directory: Path, name: str, suffix: str = "") -> Path:
    name = safe_name(name)
    path = directory / (name + suffix)
    i = 1
    while os.path.lexists(path):
        i += 1
        path = directory / f"{name} ({i}){suffix}"
    return path


def playlist_bytes(title: str, author: str, hashes: Iterable[str],
                   songs: dict[str, Song], cover: bytes | None) -> bytes:
    items = []
    for digest in dict.fromkeys(hashes):
        item = {"hash": digest, "levelid": "custom_level_" + digest}
        song = songs.get(digest)
        if song:
            item.update(songName=song.title, levelAuthorName=song.mapper)
        items.append(item)
    playlist = {
        "playlistTitle": title.strip(),
        "playlistAuthor": author.strip() or AUTHOR,
        "playlistDescription": f"使用 BSSFM Python 导出。原项目 WGzeyu · {UPSTREAM}",
        "songs": items,
    }
    if cover:
        playlist["image"] = "data:image/png;base64," + base64.b64encode(cover).decode("ascii")
    return json.dumps(playlist, indent=2, ensure_ascii=False).encode("utf-8")


def export_packs(packs: list[Pack], directory: Path, author: str,
                 images: dict[Pack, bytes | None], ascii_names: bool = False,
                 progress: Progress = quiet) -> ExportReport:
    report = ExportReport()
    for index, pack in enumerate(packs, 1):
        progress(f"正在导出 {index} / {len(packs)}  ·  {pack.name}")
        scan = scan_pack(pack.path, progress)
        report.scans[pack] = scan
        report.notes.extend(f"{pack.name} / {path.name} ‒ {err}" for path, err in scan.issues)
        if scan.archives:
            report.notes.append(f"{pack.name} 内有 {scan.archives} 个 ZIP，请解压后再导出其中的歌曲。")
        if not scan.songs:
            report.notes.append(f"「{pack.name}」没有可导出的谱面，已跳过。")
            continue
        songs = {song.digest: song for song in scan.songs}
        report.notes.extend(f"{song.title} ‒ {song.warning}" for song in scan.songs if song.warning)
        name = f"Playlist_{index:03d}" if ascii_names else pack.name
        dest = vacant(directory, name, ".bplist")
        try:
            write_new(dest, playlist_bytes(pack.name, author, songs, songs, images.get(pack)))
        except OSError as exc:
            report.notes.append(f"写入 {dest.name} 失败，{exc}")
            continue
        report.files.append(dest)
        report.total += len(songs)
    return report


def favorite_hashes(save: Path) -> list[str]:
    try:
        data = json.loads(save.read_text("utf-8-sig"))
    except (ValueError, RecursionError) as exc:
        raise ValueError("无法解析所选存档，请选择有效的 PlayerData.dat。") from exc
    if not isinstance(data, dict):
        raise ValueError("存档格式错误，请检查 PlayerData.dat。")
    players = data.get("localPlayers", data.get("_localPlayers", [data]))
    if not isinstance(players, list):
        raise ValueError("存档中的玩家列表无法识别。")
    hashes: dict[str, None] = {}
    for player in players:
        if not isinstance(player, dict):
            continue
        ids = player.get("favoritesLevelIds", player.get("_favoritesLevelIds", []))
        if isinstance(ids, list):
            for level in ids:
                match = CUSTOM_ID.fullmatch(level.strip()) if isinstance(level, str) else None
                if match:
                    hashes[match.group(1).upper()] = None
    if not hashes:
        raise ValueError("没有找到收藏的自定义歌曲。内置曲目不包含在导出范围内。")
    return list(hashes)


def _cached_songs(cache: Path, base: Path, wanted: set[str]) -> Iterable[Song]:
    if not cache.is_file():
        return
    try:
        records = json.loads(cache.read_text("utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        return
    if not isinstance(records, dict):
        return
    for relative, value in records.items():
        digest = value.get("songHash") if isinstance(value, dict) else value
        if not isinstance(digest, str) or digest.upper() not in wanted:
            continue
        folder = base / relative.replace("\\", os.sep)
        try:
            # Cached paths can become stale after moving or updating a map.
            song = read_song(folder)
            if song.digest == digest.upper():
                yield song
        except (ValueError, OSError, RecursionError):
            continue


def find_favorites(hashes: list[str], game: Path | None, roots: Iterable[Path],
                   progress: Progress = quiet) -> dict[str, Song]:
    wanted = set(hashes)
    result: dict[str, Song] = {}
    folders = list(roots)
    if game:
        progress("正在核对 SongCore 缓存")
        for cache in (game / CACHE, game / "SongHashData.dat"):
            for song in _cached_songs(cache, game, wanted):
                result[song.digest] = song
                wanted.discard(song.digest)
        folders += [game / "Beat Saber_Data" / name for name in ("CustomLevels", "CustomWIPLevels")]
    seen: set[str] = set()
    for root in folders:
        if not wanted:
            break
        key = path_key(root)
        if key in seen:
            continue
        seen.add(key)
        for song in scan_pack(root, progress).songs:
            if song.digest in wanted:
                result[song.digest] = song
                wanted.remove(song.digest)
    return result


def copy_song(source: Path, directory: Path) -> Path:
    """Stage a complete local map, never following a link to other files."""
    if directory.resolve().is_relative_to(source.resolve()):
        raise ValueError("导出位置不能位于待复制歌曲内。")
    if is_link(source):
        raise ValueError("为避免复制链接目标，已跳过链接目录。")
    directory.mkdir(parents=True, exist_ok=True)
    target = vacant(directory, source.name)

    def check_entries(parent: str, names: list[str]) -> list[str]:
        if any(is_link(Path(parent) / name) for name in names):
            raise ValueError("歌曲中包含链接，未复制。")
        return []

    with tempfile.TemporaryDirectory(dir=directory, prefix=".copy-") as staging:
        staged = Path(staging) / "map"
        shutil.copytree(source, staged, ignore=check_entries)
        retry_windows_move(lambda: staged.rename(target))
    return target


def export_favorites(save: Path, directory: Path, game: Path | None, roots: list[Path],
                     author: str, cover: bytes, copy_files: bool, ascii_names: bool = False,
                     progress: Progress = quiet) -> ExportReport:
    hashes = favorite_hashes(save)
    report = ExportReport(total=len(hashes))
    songs = find_favorites(hashes, game, roots, progress) if copy_files else {}
    name = "Favorites" if ascii_names else "我的收藏"
    dest = vacant(directory, name, ".bplist")
    write_new(dest, playlist_bytes("我的收藏", author, hashes, songs, cover))
    report.files.append(dest)
    if copy_files:
        output = vacant(directory, name + " - Songs")
        for index, digest in enumerate(hashes, 1):
            progress(f"复制收藏  ·  {index} / {len(hashes)}")
            song = songs.get(digest)
            if not song:
                report.notes.append(f"本地未找到，仍保留在歌单中  {digest}")
                continue
            try:
                copy_song(song.folder, output)
                report.copied += 1
            except (OSError, ValueError, RuntimeError) as exc:
                report.notes.append(f"{song.title} 复制失败，{exc}")
    return report
