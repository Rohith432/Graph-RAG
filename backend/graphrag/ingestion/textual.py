"""Plain text formats: TXT, Markdown, source code, CSV, HTML, JSON, XML."""

from __future__ import annotations

import csv
import io
import json
import re

from bs4 import BeautifulSoup, NavigableString, Tag
from bs4.element import PreformattedString
from defusedxml import DefusedXmlException, ElementTree

from ..interfaces import IngestError
from .safety import decode
from .text import Headings, Out, date_line, iso_date

_MAX_DEPTH = 64


def _text(data: bytes, out: Out) -> str:
    text, fallback = decode(data)
    if fallback:
        out.warnings.append("The file is not UTF-8; it was read as Windows-1252.")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def parse_txt(data: bytes, out: Out) -> None:
    text = _text(data, out)
    out.set_meta("doc_date", date_line(text))
    out.paragraphs(text)


def parse_code(data: bytes, out: Out) -> None:
    for part in re.split(r"\n[ \t]*\n(?=\S)", _text(data, out)):  # split only before unindented lines
        out.add(part, "code")


_INLINE = (
    (re.compile(r"!?\[([^\]\n]+)\]\([^)\s]+(?:\s+\"[^\"]*\")?\)"), r"\1"),  # link or image: keep its words
    (re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1"), r"\2"),
    (re.compile(r"(?<![\w*])\*(?=[^\s*])([^*\n]+?)(?<=\S)\*(?![\w*])"), r"\1"),
)


def plain_markdown(text: str) -> str:
    """Drop emphasis and link syntax, which would otherwise end up inside names and quotes."""
    for pattern, kept in _INLINE:
        text = pattern.sub(kept, text)
    return text


def parse_markdown(data: bytes, out: Out) -> None:
    text = _text(data, out)
    if front := re.match(r"---\n(.*?)\n---\n", text, re.S):
        for key, value in re.findall(r"^(title|author|date):[ \t]*[\"']?(.*?)[\"']?[ \t]*$", front.group(1), re.M):
            out.set_meta("doc_date" if key == "date" else key, iso_date(value) if key == "date" else value)
        text = text[front.end() :]
    if "doc_date" not in out.meta:
        out.set_meta("doc_date", date_line(text))
    headings, buffer, lines, i = Headings(), [], text.split("\n"), 0

    def flush() -> None:
        kind = "list" if buffer and re.match(r"\s*([-*+]|\d+[.)])\s", buffer[0]) else "text"
        out.add(plain_markdown("\n".join(buffer)), kind, section=headings.path)
        buffer.clear()

    while i < len(lines):
        line = lines[i]
        if fence := re.match(r"\s*(```+|~~~+)", line):
            flush()
            end = i + 1
            while end < len(lines) and not lines[end].strip().startswith(fence.group(1)):
                end += 1
            out.add("\n".join(lines[i + 1 : end]), "code", section=headings.path)
            i = end + 1
            continue
        if heading := re.match(r"(#{1,6})\s+(.*?)\s*#*\s*$", line):
            flush()
            words = plain_markdown(heading.group(2))
            if len(heading.group(1)) == 1 and "title" not in out.meta:
                out.set_meta("title", words)
            out.add(words, "heading", section=headings.push(len(heading.group(1)), words))
        elif (
            "|" in line
            and i + 1 < len(lines)
            and re.fullmatch(r"\s*\|?[\s:|-]*-{2,}[\s:|-]*", lines[i + 1])
            and "|" in lines[i + 1]
        ):
            flush()
            rows = [line]
            i += 2
            while i < len(lines) and "|" in lines[i]:
                rows.append(lines[i])
                i += 1
            out.table(([plain_markdown(c.strip()) for c in r.strip().strip("|").split("|")] for r in rows), section=headings.path)
            continue
        elif not line.strip():
            flush()
        else:
            buffer.append(line)
        i += 1
    flush()


def parse_csv(data: bytes, out: Out) -> None:
    text = _text(data, out)
    try:
        dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    out.table(csv.reader(io.StringIO(text), dialect))


_DROP = ("script", "style", "noscript", "template", "iframe", "object", "svg", "canvas", "select")
_BLOCK = frozenset(
    "address article aside blockquote body br caption dd details dialog div dl dt fieldset figcaption figure footer form "
    "header hr html li main nav ol p section summary ul".split()
)


def _hidden(tag: Tag) -> bool:
    style = re.sub(r"\s", "", str(tag.get("style", ""))).lower()
    return (
        tag.has_attr("hidden")
        or str(tag.get("aria-hidden", "")).lower() == "true"
        or bool(re.search(r"display:none|visibility:hidden|(font-size|opacity):0(?![.\d])", style))
    )


def parse_html(data: bytes, out: Out) -> None:
    soup = BeautifulSoup(_text(data, out), "lxml")
    for tag in soup.find_all(True):
        if not tag.decomposed and (tag.name in _DROP or _hidden(tag)):
            tag.decompose()
    if soup.title:
        out.set_meta("title", soup.title.get_text())
    for meta in soup.find_all("meta"):
        name = str(meta.get("name") or meta.get("property") or "").lower()
        content = str(meta.get("content") or "")
        if name == "author":
            out.set_meta("author", content)
        elif name in ("date", "dc.date", "article:published_time"):
            out.set_meta("doc_date", iso_date(content))
        elif name == "article:modified_time":
            out.set_meta("modified", content)
    headings, buffer = Headings(), []

    def flush(kind: str = "text") -> None:
        out.add(" ".join("".join(buffer).split()), kind, section=headings.path)
        buffer.clear()

    # Iterative walk: untrusted nesting depth must not hit the recursion limit. None marks "end of block".
    stack: list = [soup.body or soup]
    while stack:
        node = stack.pop()
        if node is None:
            flush()
        elif isinstance(node, NavigableString):
            if not isinstance(node, PreformattedString):  # comments, doctypes, CDATA
                buffer.append(str(node))
        elif re.fullmatch(r"h[1-6]", node.name):
            flush()
            title = " ".join(node.get_text(" ").split())
            if title:
                out.add(title, "heading", section=headings.push(int(node.name[1]), title))
        elif node.name == "pre":
            flush()
            out.add(node.get_text(), "code", section=headings.path)
        elif node.name == "table":
            flush()
            rows = [r for r in node.find_all("tr") if r.find_parent("table") is node]
            out.table(
                ([c.get_text(" ", strip=True) for c in r.find_all(["td", "th"], recursive=False)] for r in rows),
                section=headings.path,
            )
        else:
            if node.name in _BLOCK:
                flush()
                stack.append(None)
            if node.name in ("td", "th", "img"):
                buffer.append(" ")
            stack.extend(reversed(node.contents))
    flush()
    if "doc_date" not in out.meta:
        out.set_meta("doc_date", date_line("\n".join(b.text for b in out.blocks[:20])))


def _scalar(value: object) -> str:
    return value if isinstance(value, str) else json.dumps(value)


def _flatten(value: object, path: str, lines: list[str], depth: int) -> None:
    if depth > _MAX_DEPTH:
        raise IngestError("The file is nested too deeply.")
    if isinstance(value, dict):
        for key, item in value.items():
            _flatten(item, f"{path}.{key}" if path else str(key), lines, depth + 1)
    elif isinstance(value, list):
        for n, item in enumerate(value, 1):
            _flatten(item, f"{path}[{n}]", lines, depth + 1)
    else:
        lines.append(f"{path}: {_scalar(value)}" if path else _scalar(value))


def _records(value: object) -> bool:
    return (
        isinstance(value, list)
        and bool(value)
        and all(isinstance(r, dict) and not any(isinstance(v, dict | list) for v in r.values()) for r in value)
    )


def parse_json(data: bytes, out: Out) -> None:
    try:
        value = json.loads(_text(data, out))
    except (ValueError, RecursionError):
        raise IngestError("The file is not valid JSON.") from None
    if isinstance(value, dict):
        out.set_meta("doc_date", iso_date(str(value.get("date", ""))))
    for key, item in value.items() if isinstance(value, dict) else [(None, value)]:
        if _records(item):
            columns = list(dict.fromkeys(k for row in item for k in row))
            rows = ([None if row.get(c) is None else _scalar(row[c]) for c in columns] for row in item)
            out.table([columns, *rows], section=key)
        else:
            lines: list[str] = []
            _flatten(item, key or "", lines, 0)
            out.add("\n".join(lines), "list", section=key)


def parse_xml(data: bytes, out: Out) -> None:
    try:
        root = ElementTree.fromstring(data, forbid_dtd=True)
    except DefusedXmlException:
        raise IngestError("XML with a DTD or entity declarations is not allowed.") from None
    except ElementTree.ParseError:
        raise IngestError("The file is not valid XML.") from None

    def local(name: str) -> str:
        return name.rsplit("}", 1)[-1]

    for child in [root] if not len(root) else list(root):
        lines: list[str] = []
        stack = [(child, local(child.tag), 0)]
        while stack:
            node, path, depth = stack.pop()
            if depth > _MAX_DEPTH:
                raise IngestError("The file is nested too deeply.")
            lines += [f"{path}@{local(k)}: {v}" for k, v in node.attrib.items()]
            if node.text and node.text.strip():
                lines.append(f"{path}: {' '.join(node.text.split())}")
            if node is not child and node.tail and node.tail.strip():
                lines.append(" ".join(node.tail.split()))
            stack.extend((c, f"{path}/{local(c.tag)}", depth + 1) for c in reversed(node))
        out.add("\n".join(lines), "list", section=local(child.tag))
    out.set_meta("doc_date", date_line("\n".join(b.text for b in out.blocks[:20])))
