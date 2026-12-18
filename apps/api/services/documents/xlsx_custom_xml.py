# apps/api/services/documents/xlsx_custom_xml.py

"""Custom XML parts that workbook edits carry across. Runs only inside the document worker.

SharePoint adds these parts to workbooks in its libraries to hold the content
type and library properties. openpyxl drops them when it saves, so an edit
copies them from the source unchanged and links them again.
"""

import io
import re
import shutil
import zipfile
from typing import Any

from services.documents.precheck import PackageLimits, precheck_package
from services.documents.xlsx_preservation import part_relationships

_CONTENT_TYPES = "[Content_Types].xml"
_CONTENT_TYPES_NAMESPACE = "{http://schemas.openxmlformats.org/package/2006/content-types}"
_PACKAGE_NAMESPACE = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_CUSTOM_XML = f"{_OFFICE}/customXml"
_CUSTOM_XML_PROPERTIES = f"{_OFFICE}/customXmlProps"
_PROPERTIES_TYPE = "application/vnd.openxmlformats-officedocument.customXmlProperties+xml"
# The parts that can link to custom XML, with their relationship parts.
_OWNERS = {"": "_rels/.rels", "xl/workbook.xml": "xl/_rels/workbook.xml.rels"}
CUSTOM_XML_PARTS = re.compile(r"^customxml/(?:[^/]+\.xml|_rels/[^/]+\.xml\.rels)$")


def has_unlinked_custom_xml(archive: zipfile.ZipFile) -> bool:
    """Whether any custom XML part falls outside the links an edit can restore."""
    parts = _custom_xml_parts(archive)
    linked: set[str] = set()
    for item in {item for items in _linked_items(archive).values() for item in items}:
        linked |= {item, _relationships_part(item)}
        for relationship in part_relationships(archive, item).values():
            if relationship.kind != _CUSTOM_XML_PROPERTIES or relationship.target not in parts:
                return True
            linked.add(relationship.target)
    return not parts <= linked


def restore_custom_xml(source: zipfile.ZipFile, output: bytes, limits: PackageLimits) -> bytes:
    """Copies the source's custom XML parts into a saved workbook and links them."""
    parts = _custom_xml_parts(source)
    if not parts:
        return output
    linked = _linked_items(source)
    properties = {
        relationship.target
        for items in linked.values()
        for item in items
        for relationship in part_relationships(source, item).values()
    }
    restored = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(output)) as saved,
        zipfile.ZipFile(restored, "w", zipfile.ZIP_DEFLATED) as target,
    ):
        owners = {rels: linked[owner] for owner, rels in _OWNERS.items()}
        for part in saved.namelist():
            if part == _CONTENT_TYPES:
                target.writestr(part, _with_content_types(saved.read(part), properties))
            elif owners.get(part):
                target.writestr(part, _with_links(saved.read(part), owners[part]))
            else:
                _copy(saved, target, part)
        for part in sorted(parts):
            _copy(source, target, part)
    data = restored.getvalue()
    precheck_package(data, limits)
    return data


def _custom_xml_parts(archive: zipfile.ZipFile) -> set[str]:
    return {part for part in archive.namelist() if CUSTOM_XML_PARTS.match(part.lower())}


def _linked_items(archive: zipfile.ZipFile) -> dict[str, list[str]]:
    parts = _custom_xml_parts(archive)
    return {
        owner: [
            relationship.target
            for relationship in part_relationships(archive, owner).values()
            if relationship.kind == _CUSTOM_XML and relationship.target in parts
        ]
        for owner in _OWNERS
    }


def _relationships_part(item: str) -> str:
    directory, filename = item.rsplit("/", 1)
    return f"{directory}/_rels/{filename}.rels"


def _copy(source: zipfile.ZipFile, target: zipfile.ZipFile, part: str) -> None:
    with source.open(part) as reader, target.open(part, "w") as writer:
        shutil.copyfileobj(reader, writer)


def _with_content_types(content: bytes, properties: set[str | None]) -> bytes:
    root = _parse(content)
    for part in sorted(filter(None, properties)):
        override = root.makeelement(f"{_CONTENT_TYPES_NAMESPACE}Override")
        override.set("PartName", f"/{part}")
        override.set("ContentType", _PROPERTIES_TYPE)
        root.append(override)
    return _serialise(root)


def _with_links(content: bytes, items: list[str]) -> bytes:
    root = _parse(content)
    for index, item in enumerate(items, start=1):
        link = root.makeelement(f"{_PACKAGE_NAMESPACE}Relationship")
        link.set("Id", f"rIdCustomXml{index}")
        link.set("Type", _CUSTOM_XML)
        link.set("Target", f"/{item}")
        root.append(link)
    return _serialise(root)


def _parse(content: bytes) -> Any:
    from lxml import etree

    return etree.fromstring(content, etree.XMLParser(resolve_entities=False, no_network=True))


def _serialise(root: Any) -> bytes:
    from lxml import etree

    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
