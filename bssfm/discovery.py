"""Local Beat Saber and SongCore discovery. No registry writes or network calls."""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Iterable

GAME_EXE = "Beat Saber.exe"
CONFIG = Path("UserData/SongCore/folders.xml")
CACHE = Path("UserData/SongCore/SongHashData.dat")
SAVES = Path("LocalLow/Hyperbolic Magnetism/Beat Saber/PlayerData.dat")


def player_data() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")).parent / SAVES


def local_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local/share")) / "BSSFM-Python"


def valid_game(root: Path) -> bool:
    return (root / GAME_EXE).is_file() or (root / CONFIG).is_file()


def steam_libraries(steam: Path) -> Iterable[Path]:
    yield steam
    try:
        data = (steam / "steamapps/libraryfolders.vdf").read_text("utf-8-sig", errors="replace")
    except OSError:
        return
    for key, value in re.findall(r'"(path|\d+)"\s*"([^"]+)"', data, re.I):
        path = Path(value.replace("\\\\", "\\"))
        if path.is_absolute():
            yield path


def _registry_libraries() -> Iterable[tuple[str, Path]]:
    if sys.platform != "win32":
        return
    import winreg as reg
    for hive, key, name in (
        (reg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
        (reg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
        (reg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
    ):
        try:
            with reg.OpenKey(hive, key) as handle:
                yield "Steam", Path(reg.QueryValueEx(handle, name)[0])
        except OSError:
            pass
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, r"SOFTWARE\Oculus VR, LLC\Oculus\Libraries") as libs:
            for i in range(reg.QueryInfoKey(libs)[0]):
                try:
                    with reg.OpenKey(libs, reg.EnumKey(libs, i)) as key:
                        yield "Oculus", Path(reg.QueryValueEx(key, "OriginalPath")[0])
                except OSError:
                    continue
    except OSError:
        pass


def _candidates() -> Iterable[Path]:
    yield Path.cwd()
    yield Path(sys.argv[0]).absolute().parent
    libs = list(_registry_libraries())
    if os.name == "nt":
        import ctypes
        libs.append(("Steam", Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam"))
        libs.append(("Oculus", Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Oculus/Software"))
        for drive in os.listdrives():
            if ctypes.windll.kernel32.GetDriveTypeW(str(drive)) != 3:
                continue
            libs.append(("Steam", Path(drive) / "SteamLibrary"))
            for suffix in ("Oculus", "Oculus Apps"):
                libs.append(("Oculus", Path(drive) / suffix))
    for platform, lib in libs:
        if platform == "Steam":
            for base in steam_libraries(lib):
                yield base / "steamapps/common/Beat Saber"
        else:
            yield lib / "Software/hyperbolic-magnetism-beat-saber"


def find_games(preferred: Path | None = None) -> list[Path]:
    candidates = ([preferred] if preferred else []) + list(_candidates())
    return [path for path in dict.fromkeys(candidates) if valid_game(path)]


def mod_status(root: Path) -> tuple[str, str]:
    active = (root / "Plugins/SongCore.dll").is_file()
    pending = (root / "IPA/Pending/Plugins/SongCore.dll").is_file()
    configured = (root / CONFIG).is_file()
    if pending:
        return "warn", "SongCore 待启用"
    if active and configured:
        try:
            # Use the log only for diagnostics. A previous load is not live status.
            with (root / "Logs/_latest.log").open("rb") as stream:
                length = stream.seek(0, os.SEEK_END)
                stream.seek(max(0, length - 2 * 1024 * 1024))
                for line in stream:
                    line = line.lower()
                    if b"songcore" in line and b"error reading folders.xml" in line:
                        return "warn", "SongCore 配置读取失败"
        except OSError:
            pass
        return "ok", "SongCore 已安装"
    if active:
        return "warn", "SongCore 已安装 · 待初始化"
    if configured:
        return "warn", "仅检测到配置"
    return "warn", "未检测到 SongCore"


def playlist_author(root: Path | None) -> str:
    if root:
        try:
            config = json.loads((root / "UserData/PlaylistManager.json").read_text("utf-8-sig"))
            if isinstance(config, dict) and isinstance(config.get("AuthorName"), str):
                return config["AuthorName"].strip()
        except (OSError, ValueError):
            pass
    return ""
