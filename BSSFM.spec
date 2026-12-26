"""One-file Windows build for the offline Qt Widgets application."""
import sys
from pathlib import Path

sys.path.insert(0, SPECPATH)
from build import EXE_NAME, FAST_NAME, ROOT, SOURCE, TEMP, version_file

excludes = ["PySide6.QtNetwork", "urllib.request", "http.client", "ftplib", "ssl", "_ssl"]

a = Analysis(
    [str(ROOT / "main.py")],
    datas=[(str(SOURCE), ".")],
    excludes=excludes,
    optimize=2,
)


def needed(destination):
    path = Path(destination).as_posix().lower()
    # Windows 10/11 supplies the Universal CRT. Ignore app-local versions
    # collected from other applications on the build machine's PATH.
    if path == "ucrtbase.dll" or path.startswith("api-ms-win-"):
        return False
    if path.startswith("pyside6/translations/"):
        return path == "pyside6/translations/qtbase_zh_cn.qm"
    if path.startswith("pyside6/plugins/"):
        # Keep the full image reader set for covers referenced by existing XML.
        return path.startswith(("pyside6/plugins/imageformats/", "pyside6/plugins/iconengines/")) or path in {
            "pyside6/plugins/platforms/qwindows.dll",
            "pyside6/plugins/platforms/qoffscreen.dll",
        }
    # The application uses raster widgets. The unused touch input plugin
    # can pull in QtNetwork during dependency analysis.
    return path not in {"pyside6/opengl32sw.dll", "pyside6/qt6network.dll", "pyside6/qtnetwork.pyd"}


binaries = [entry for entry in a.binaries if needed(entry[0])]
datas = [entry for entry in a.datas if needed(entry[0])]
pyz = PYZ(a.pure)


def package(name, libraries):
    return EXE(
        pyz, a.scripts, libraries, datas, [],
        name=name,
        console=False,
        upx=False,
        icon=str(TEMP / "BSSFM.ico"),
        version=str(version_file(name)),
    )


fast = package(FAST_NAME, binaries)
if "--with-compact" in sys.argv[1:]:
    # Keep the optional backend if this Python needs it for either hash.
    compact = binaries
    if {"_sha1", "_sha2"}.issubset(sys.builtin_module_names):
        compact = [entry for entry in binaries if entry[0].lower() not in {"_hashlib.pyd", "libcrypto-3.dll"}]
    exe = package(EXE_NAME, compact)
