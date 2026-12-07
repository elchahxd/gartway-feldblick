"""Bereinigung eines hochgeladenen Logos im Format SVG.

Erlaubt sind nur Formen, Verläufe und Text mit Darstellungsattributen. Skripte,
Ereignisattribute, eingebettete Fremdinhalte, Animationen, Stilblöcke und Verweise
außerhalb des Dokuments werden entfernt. DOCTYPE und Entitäten lehnt die Prüfung ab,
bevor der Parser sie sieht.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
MAX_BYTES = 100_000
MAX_ELEMENTS = 2_000
MAX_DEPTH = 100

ELEMENTS = frozenset(
    {
        "svg",
        "g",
        "path",
        "rect",
        "circle",
        "ellipse",
        "line",
        "polyline",
        "polygon",
        "defs",
        "linearGradient",
        "radialGradient",
        "stop",
        "clipPath",
        "title",
        "desc",
        "text",
        "tspan",
        "use",
        "symbol",
    }
)
ATTRIBUTES = frozenset(
    {
        "id",
        "d",
        "x",
        "y",
        "x1",
        "y1",
        "x2",
        "y2",
        "cx",
        "cy",
        "r",
        "rx",
        "ry",
        "fx",
        "fy",
        "width",
        "height",
        "viewBox",
        "points",
        "transform",
        "fill",
        "fill-opacity",
        "fill-rule",
        "stroke",
        "stroke-width",
        "stroke-linecap",
        "stroke-linejoin",
        "stroke-opacity",
        "stroke-dasharray",
        "stroke-dashoffset",
        "stroke-miterlimit",
        "opacity",
        "offset",
        "stop-color",
        "stop-opacity",
        "gradientUnits",
        "gradientTransform",
        "spreadMethod",
        "clip-path",
        "clip-rule",
        "clipPathUnits",
        "preserveAspectRatio",
        "version",
        "font-family",
        "font-size",
        "font-weight",
        "font-style",
        "text-anchor",
        "dominant-baseline",
        "letter-spacing",
        "style",
        "href",
    }
)
STYLE_PROPERTIES = frozenset(
    {
        "fill",
        "fill-opacity",
        "fill-rule",
        "stroke",
        "stroke-width",
        "stroke-linecap",
        "stroke-linejoin",
        "stroke-opacity",
        "stroke-dasharray",
        "stroke-miterlimit",
        "opacity",
        "stop-color",
        "stop-opacity",
        "font-family",
        "font-size",
        "font-weight",
        "font-style",
        "text-anchor",
        "letter-spacing",
        "display",
        "visibility",
    }
)
_FORBIDDEN_MARKUP = re.compile(r"<!(DOCTYPE|ENTITY)|<\?xml-stylesheet", re.IGNORECASE)
_URL = re.compile(r"url\(\s*(['\"]?)(.*?)\1\s*\)", re.IGNORECASE)
_DIMENSION = re.compile(r"\d+(\.\d+)?")
_DANGER = re.compile(r"javascript:|data:|expression\s*\(|@import|\\", re.IGNORECASE)


class SvgRejectedError(ValueError):
    """Das Logo lässt sich nicht als SVG lesen oder überschreitet eine Grenze."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass
class CleanedSvg:
    svg: str
    removed_elements: list[str] = field(default_factory=list)
    removed_attributes: list[str] = field(default_factory=list)


def _depth(root: ET.Element) -> int:
    deepest = 0
    pending = [(root, 1)]
    while pending:
        element, level = pending.pop()
        deepest = max(deepest, level)
        pending.extend((child, level + 1) for child in element)
    return deepest


def _local(tag: str) -> tuple[str | None, str]:
    if tag.startswith("{"):
        namespace, _, name = tag[1:].partition("}")
        return namespace, name
    return None, tag


def _safe_value(value: str) -> bool:
    if _DANGER.search(value):
        return False
    return all(target.startswith("#") for _, target in _URL.findall(value))


def _clean_style(value: str) -> str:
    kept = []
    for declaration in value.split(";"):
        name, _, raw = declaration.partition(":")
        name, raw = name.strip().lower(), raw.strip()
        if name in STYLE_PROPERTIES and raw and _safe_value(raw):
            kept.append(f"{name}:{raw}")
    return ";".join(kept)


def sanitize(text: str) -> CleanedSvg:
    """Liefert ein bereinigtes SVG oder lehnt es mit Begründung ab."""
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise SvgRejectedError("zu_gross")
    if _FORBIDDEN_MARKUP.search(text):
        raise SvgRejectedError("doctype")
    try:
        # Ohne DOCTYPE gibt es keine Entitäten, externe lädt expat ohnehin nicht nach.
        root = ET.fromstring(text)  # noqa: S314
    except ET.ParseError:
        raise SvgRejectedError("kein_xml") from None
    namespace, name = _local(root.tag)
    if name != "svg" or namespace not in (SVG_NS, None):
        raise SvgRejectedError("kein_svg")
    if sum(1 for _ in root.iter()) > MAX_ELEMENTS:
        raise SvgRejectedError("zu_viele_elemente")
    if _depth(root) > MAX_DEPTH:
        raise SvgRejectedError("zu_tief")
    result = CleanedSvg(svg="")
    removed_elements: set[str] = set()
    removed_attributes: set[str] = set()

    def visit(element: ET.Element) -> None:
        for child in list(element):
            child_ns, child_name = _local(child.tag) if isinstance(child.tag, str) else (None, "")
            if child_ns not in (SVG_NS, None) or child_name not in ELEMENTS:
                removed_elements.add(child_name or "kommentar")
                element.remove(child)
                continue
            child.tag = f"{{{SVG_NS}}}{child_name}"
            visit(child)
        for key in list(element.attrib):
            value = element.attrib.pop(key)
            attr_ns, attr_name = _local(key)
            if attr_ns not in (None, XLINK_NS) or attr_name not in ATTRIBUTES:
                removed_attributes.add(attr_name)
                continue
            if attr_ns == XLINK_NS and attr_name != "href":
                removed_attributes.add(attr_name)
                continue
            if attr_name == "href" and not value.startswith("#"):
                removed_attributes.add("href")
                continue
            if attr_name == "style":
                value = _clean_style(value)
                if not value:
                    removed_attributes.add("style")
                    continue
            elif not _safe_value(value):
                removed_attributes.add(attr_name)
                continue
            element.set(attr_name, value)

    root.tag = f"{{{SVG_NS}}}svg"
    visit(root)
    if "viewBox" not in root.attrib:
        width, height = root.get("width"), root.get("height")
        if not (width and height and _DIMENSION.fullmatch(width) and _DIMENSION.fullmatch(height)):
            raise SvgRejectedError("ohne_viewbox")
        root.set("viewBox", f"0 0 {width} {height}")
    ET.register_namespace("", SVG_NS)
    result.svg = ET.tostring(root, encoding="unicode")
    result.removed_elements = sorted(removed_elements)
    result.removed_attributes = sorted(removed_attributes)
    return result
