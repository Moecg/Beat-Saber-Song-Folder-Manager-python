"""Round-trip SongCore XML, including comments, samples and fields added by mods."""
from __future__ import annotations

import hashlib
import os
import re
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable
from xml.dom import Node, minidom
from xml.parsers.expat import ExpatError

from .library import Pack, path_key


def _parse(content: bytes) -> minidom.Document:
    if b"<!DOCTYPE" in content.replace(b"\x00", b"").upper():
        raise ValueError("配置含有不支持的 DTD，未做更改。")
    try:
        doc = minidom.parseString(content)
    except (ExpatError, UnicodeError, LookupError) as exc:
        raise ValueError(f"配置 XML 无法解析，未做更改。\n{exc}") from exc
    if doc.documentElement.tagName != "folders":
        raise ValueError("配置根节点应为 <folders>，未做更改。")
    return doc


def _children(node: Node, tag: str) -> list:
    return [c for c in node.childNodes if c.nodeType == Node.ELEMENT_NODE and c.tagName == tag]


def _get(node: Node, tag: str) -> str:
    fields = _children(node, tag)
    if not fields:
        return ""
    return "".join(n.data for n in fields[0].childNodes
                   if n.nodeType in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE)).strip()


def _flag(node: Node, tag: str) -> bool:
    value = _get(node, tag).lower()
    if value not in {"", "true", "false", "0", "1"}:
        raise ValueError(f"{tag} 的值无效，未更改配置。")
    return value in {"true", "1"}


def _set(doc: minidom.Document, node: Node, tag: str, value: str) -> None:
    fields = _children(node, tag)
    if fields:
        child = fields[0]
        for item in list(child.childNodes):
            if item.nodeType in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE):
                child.removeChild(item)
    else:
        node.appendChild(doc.createTextNode("\n    "))
        child = node.appendChild(doc.createElement(tag))
    child.appendChild(doc.createTextNode(value))


def validate_packs(packs: Iterable[Pack]) -> None:
    seen, names = set(), set()
    for pack in packs:
        title = pack.name.strip()
        if not title or title.casefold() == "example" or re.search(r"[\x00-\x1f]", title):
            raise ValueError("请输入有效的曲包名称。Example 是 SongCore 保留名称。")
        if title.casefold() in names:
            raise ValueError(f"曲包名称重复，请先修改名称。\n{title}")
        if pack.mode not in (0, 1, 2):
            raise ValueError(f"不支持的曲包模式 {pack.mode}")
        key = path_key(pack.path)
        if key in seen:
            raise ValueError(f"目录重复，请检查曲包列表。\n{pack.path}")
        seen.add(key)
        names.add(title.casefold())


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def retry_windows_move(move: Callable[[], object]) -> None:
    """Retry only the final move when Windows briefly denies file access."""
    for delay in (0.015, 0.04, 0.1):
        try:
            move()
            return
        except PermissionError as exc:
            if getattr(exc, "winerror", None) not in (5, 32, 33):
                raise
            time.sleep(delay)
    move()


def write_new(path: Path, content: bytes) -> None:
    """Never overwrite another file, even if it appeared during export."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        try:
            stream.write(content)
            stream.flush()
        except OSError:
            stream.close()
            path.unlink(missing_ok=True)
            raise


class FolderConfig:
    def __init__(self, path: Path, base: Path):
        self.path = path
        self.base = base.absolute()
        self.images = self.base / "UserData/Beat-Saber-Song-Folder-Manager"
        # Old backups still refer to PythonCovers. Only write to the parent directory.
        auto_dirs = {self.images, self.images / "PythonCovers"}
        self.original = _read(path)
        doc = self._document()
        self.packs: list[Pack] = []
        for element in _children(doc.documentElement, "folder"):
            title = _get(element, "Name")
            if title == "Example":
                continue
            folder = _get(element, "Path")
            mode = _get(element, "Pack")
            if not title or not folder or mode not in {"0", "1", "2"}:
                raise ValueError(f"无法识别曲包条目「{title}」，请检查 Name、Path 和 Pack。")
            image = _get(element, "ImagePath")
            cover = self.base / image if image else None
            auto = (cover is not None and cover.parent in auto_dirs
                    and re.fullmatch(r"auto-[0-9a-f]{24}\.png", cover.name) is not None)
            self.packs.append(Pack(title, self.base / folder, int(mode), _flag(element, "WIP"),
                                   _flag(element, "CacheZIPs"), None if auto else cover,
                                   auto, element.toxml(), saved_auto_cover=cover if auto else None))

    def _document(self) -> minidom.Document:
        return _parse(self.original if self.original is not None else b"<folders/>")

    def _render(self, packs: list[Pack], covers: list[str]) -> bytes:
        doc = self._document()
        root = doc.documentElement
        for node in list(root.childNodes):
            if node.nodeType == Node.TEXT_NODE and not node.data.strip():
                root.removeChild(node)
            elif node.nodeType == Node.ELEMENT_NODE and node.tagName == "folder":
                if _get(node, "Name") != "Example":
                    root.removeChild(node)
                    continue
                root.insertBefore(doc.createTextNode("\n  "), node)
        for pack, cover in zip(packs, covers, strict=True):
            if pack.source_xml:
                source = minidom.parseString(pack.source_xml.encode("utf-8")).documentElement
                node = doc.importNode(source, True)
            else:
                node = doc.createElement("folder")
            values = {
                "Name": pack.name.strip(), "Path": str(pack.path.absolute()),
                "Pack": str(pack.mode), "WIP": str(pack.wip), "CacheZIPs": str(pack.cache_zips),
                "ImagePath": cover,
            }
            for name, value in values.items():
                _set(doc, node, name, value)
            if not pack.source_xml:
                node.appendChild(doc.createTextNode("\n  "))
            root.appendChild(doc.createTextNode("\n  "))
            root.appendChild(node)
        root.appendChild(doc.createTextNode("\n"))
        content = doc.toxml(encoding="utf-8").replace(b"?>", b"?>\n", 1)
        _parse(content)  # Verify XML before touching a known-good configuration.
        return content

    def save(self, packs: list[Pack], make_cover: Callable[[str], bytes]) -> Path | None:
        validate_packs(packs)
        if self.path.is_symlink() or _read(self.path) != self.original:
            raise ValueError("配置已被其他程序修改或指向链接。请先重新加载，避免覆盖更改。")
        images: dict[Path, bytes] = {}
        covers = []
        for pack in packs:
            if pack.auto_cover:
                png = make_cover(pack.name.strip())
                key = hashlib.sha256(png).hexdigest()[:24]
                image = self.images / f"auto-{key}.png"
                images[image] = png
                covers.append(str(image))
            else:
                covers.append(str(pack.cover.absolute()) if pack.cover else "")
        content = self._render(packs, covers)
        for path, data in images.items():
            if not path.exists():
                write_new(path, data)
            elif path.read_bytes() != data:
                raise ValueError(f"已存在内容不同的封面文件，未覆盖。\n{path}")

        def remember_covers():
            for pack, cover in zip(packs, covers, strict=True):
                pack.saved_auto_cover = Path(cover) if pack.auto_cover else None

        if content == self.original:
            remember_covers()
            return None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        backup = None
        with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as stream:
            temp = Path(stream.name)

        def replace_unchanged() -> None:
            # Another editor may have saved while Windows held a temporary lock.
            if self.path.is_symlink() or _read(self.path) != self.original:
                raise ValueError("配置在保存期间发生变化，请重新加载。")
            os.replace(temp, self.path)

        try:
            temp.write_bytes(content)
            if self.original is not None:
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
                backup = self.path.parent / "Backups" / f"{self.path.name}.{stamp}.bak"
                write_new(backup, self.original)
            retry_windows_move(replace_unchanged)
        finally:
            temp.unlink(missing_ok=True)
        self.original = content
        self.packs = list(packs)
        remember_covers()
        return backup
