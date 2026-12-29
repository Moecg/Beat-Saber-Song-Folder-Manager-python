"""Prepare an explicit, reviewable list of local files before changing folders.xml."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QFile
from PySide6.QtGui import QImageReader

from .library import Pack, Song, is_link, path_key, read_song


@dataclass(frozen=True)
class Removal:
    pack: Pack
    covers: bool
    songs: bool


@dataclass(frozen=True)
class Target:
    path: Path
    song: bool
    stamp: tuple


@dataclass
class Plan:
    targets: list[Target] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)

    @property
    def summary(self) -> str:
        songs = sum(t.song for t in self.targets)
        covers = len(self.targets) - songs
        parts = []
        if covers:
            parts.append(f"{covers} 个封面文件")
        if songs:
            parts.append(f"{songs} 个歌曲文件夹（含全部内容）")
        return "、".join(parts)

    @property
    def details(self) -> str:
        lines = [("歌曲文件夹" if t.song else "封面") + f"  ·  {t.path}" for t in self.targets]
        lines.extend(f"跳过  ·  {note}" for note in self.skipped)
        return "\n".join(lines)


def _stamp(path: Path, song: bool) -> tuple:
    if not path.is_absolute() or not path.name or ".." in path.parts:
        raise ValueError("路径无效")
    if os.name == "nt":
        from ctypes import windll
        if len(path.drive) != 2 or windll.kernel32.GetDriveTypeW(path.anchor) != 3:
            raise ValueError("仅处理本机固定磁盘")
    if is_link(path) or any(is_link(p) for p in path.parents):
        raise ValueError("路径包含链接或目录联接")
    stat = path.stat(follow_symlinks=False)
    contents = []
    if song:
        # Directory timestamps alone don't detect edits to existing map or audio files.
        with os.scandir(path) as entries:
            for entry in entries:
                if (not entry.is_file(follow_symlinks=False) or entry.is_symlink()
                        or entry.name.casefold().endswith(".zip")):
                    raise ValueError("含链接、子目录或 ZIP，已保留整个文件夹")
                item = entry.stat(follow_symlinks=False)
                contents.append((entry.name, item.st_size, item.st_mtime_ns))
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, tuple(sorted(contents))


def _protected(remaining: list[Pack], removed: list[Removal]):
    # A re-added pack or a later removal with different options must be respected.
    roots = {Path(path_key(p.path)) for p in remaining}
    covers = {Path(path_key(p.cover_file)) for p in remaining if p.cover_file}
    intact = set()
    for choice in removed:
        pack = choice.pack
        if not choice.covers and pack.cover_file:
            covers.add(Path(path_key(pack.cover_file)))
        if not choice.songs:
            intact.add(Path(path_key(pack.path)))
    parents = {part for path in roots | covers | intact for part in path.parents}

    def protected(path: Path, song: bool) -> bool:
        key = Path(path_key(path))
        # Protect unopened songs too, while allowing a cover at the pack root.
        return (key in covers or key in roots or key in intact or key in parents
                or any(p in intact for p in (key.parents if song else key.parent.parents))
                or any(parent in roots for parent in key.parents))

    return protected


def prepare(removed: list[Removal], remaining: list[Pack], progress: Callable[[int], None]) -> Plan:
    """Only consider the selected covers and songs that were visible at removal."""
    plan = Plan()
    protected = _protected(remaining, removed)
    checked = set()
    seen_songs = set()

    def add(pack: Pack, path: Path, song: Song | None = None):
        if path in checked:
            return
        checked.add(path)
        progress(len(checked))
        try:
            if song and (path.parent != pack.path or not pack.path.name):
                raise ValueError("不是曲包内的直接子目录")
            stamp = _stamp(path, song is not None)
            if protected(path, song is not None):
                raise ValueError("仍被使用或包含需要保留的文件")
            if song:
                # Browsing reads only metadata. Verify actual contents and exclude
                # duplicate maps before offering any file operation.
                current = read_song(path)
                if ((song.digest and current.digest != song.digest)
                        or (song.files and current.files != song.files)
                        or not (song.digest or song.files)):
                    raise ValueError("谱面已改变")
                if (pack, current.digest) in seen_songs:
                    raise ValueError("重复的歌曲，保留此文件夹")
                seen_songs.add((pack, current.digest))
            elif (path.suffix.lower() not in {".png", ".jpg", ".jpeg"} or not path.is_file()
                  or not QImageReader(str(path)).canRead()):
                raise ValueError("无法确认封面图片")
            plan.targets.append(Target(path, song is not None, stamp))
        except (OSError, ValueError, RuntimeError) as exc:
            plan.skipped.append(f"{path}  ·  {exc}")

    for choice in removed:
        pack = choice.pack
        if choice.covers and pack.cover_file:
            add(pack, pack.cover_file)
        if choice.songs:
            if not pack.scan or not pack.scan.songs:
                plan.skipped.append(f"{pack.name}  ·  未识别到歌曲，保留原目录")
            else:
                for song in pack.scan.songs:
                    add(pack, song.folder, song)
    # A selected custom cover inside a selected map moves with its parent.
    folders = {t.path for t in plan.targets if t.song}
    plan.targets = [t for t in plan.targets if t.song or t.path.parent not in folders]
    return plan


def recycle(path: Path) -> None:
    item = QFile(str(path))
    if not item.moveToTrash():
        raise OSError(item.errorString() or "无法移至回收站")


def execute(plan: Plan, remaining: list[Pack], progress: Callable[[int], None]) -> list[str]:
    """Run only after successful save. Never fall back to unlink or recursive removal."""
    failures = []
    protected = _protected(remaining, [])  # Save may have generated a shared automatic cover.
    for index, target in enumerate(plan.targets, 1):
        progress(index)
        path = target.path
        try:
            if _stamp(path, target.song) != target.stamp or protected(path, target.song):
                raise ValueError("文件已改变或重新被其他曲包使用")
            recycle(path)
        except (OSError, ValueError, RuntimeError) as exc:
            failures.append(f"{path}  ·  {exc}")
    return failures
