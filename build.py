"""Build the Windows executable and matching source distribution."""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from bssfm import __version__

ROOT = Path(__file__).resolve().parent
EXE_NAME = f"BSSFM-{__version__}"
FAST_NAME = EXE_NAME + "-Fast"
SOURCE = ROOT / "BSSFM-Python-source.zip"
TEMP = ROOT / "temp"


def source_archive():
    """Package the public project, including the images referenced by the README."""
    files = [".gitattributes", ".gitignore", "main.py", "build.py", "BSSFM.spec",
             "LICENSE", "README.md", "requirements.txt", "requirements-build.txt",
             "docs/images/preview.png", "docs/images/cover-preview.png",
             "docs/images/preview-remove.png", "docs/images/preview-confirm.png"]
    for pattern in ("bssfm/*.py", "tests/*.py", "third_party/*.txt"):
        files.extend(p.relative_to(ROOT).as_posix() for p in sorted(ROOT.glob(pattern)))
    with ZipFile(SOURCE, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for name in files:
            archive.write(ROOT / name, name)


def version_file(exe_name: str):
    version = tuple(map(int, __version__.split("."))) + (0,)
    info = f"""VSVersionInfo(
    ffi=FixedFileInfo(filevers={version}, prodvers={version}, mask=63, flags=0,
                     OS=262148, fileType=1, subtype=0, date=(0, 0)),
    kids=[StringFileInfo([StringTable('080404B0', [
        StringStruct('FileDescription', 'Beat Saber 曲包管理器 · Python 版'),
        StringStruct('ProductName', 'Beat Saber Song Folder Manager'),
        StringStruct('OriginalFilename', '{exe_name}.exe'),
        StringStruct('FileVersion', '{__version__}'),
        StringStruct('ProductVersion', '{__version__}'),
        StringStruct('Comments', 'Python rewrite. Original project by WGzeyu. AGPL-3.0')
    ])]), VarFileInfo([VarStruct('Translation', [2052, 1200])])]
)"""
    path = TEMP / f"{exe_name}-version.txt"
    path.write_text(info, encoding="utf-8")
    return path


def main():
    parser = argparse.ArgumentParser(description="构建 BSSFM 快速扫描版")
    parser.add_argument("--with-compact", action="store_true", help="额外生成精简版")
    # v1.1.6 used --with-fast to request both variants.
    parser.add_argument("--with-fast", dest="with_compact", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if sys.platform != "win32":
        raise SystemExit("请在 Windows x64 上打包。")
    TEMP.mkdir(exist_ok=True)
    os.environ["PYINSTALLER_CONFIG_DIR"] = str(TEMP / "installer-cache")
    os.environ["TEMP"] = os.environ["TMP"] = str(TEMP)
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtWidgets import QApplication
    from bssfm.art import logo

    app = QApplication([])
    icon = TEMP / "BSSFM.ico"
    if not logo().save(str(icon)):
        raise SystemExit("无法生成应用图标")
    source_archive()
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--distpath", str(ROOT),
        "--workpath", str(TEMP / "build" / EXE_NAME), str(ROOT / "BSSFM.spec"),
        *(["--", "--with-compact"] if args.with_compact else []),
    ], cwd=ROOT, check=True)
    app.quit()
    for name in ([FAST_NAME, EXE_NAME] if args.with_compact else [FAST_NAME]):
        program = ROOT / f"{name}.exe"
        print(f"Built {program} ({program.stat().st_size / 1024**2:.2f} MiB)")
    print(SOURCE)


if __name__ == "__main__":
    main()
