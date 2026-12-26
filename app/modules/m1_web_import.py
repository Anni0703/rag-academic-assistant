"""
MODULE 1 (extension) - Add a document from a link
=================================================
Staff can paste a link instead of uploading a file. The server downloads it
and sends it through the normal Module 1 indexing flow.

Supported links:
  * direct links to PDF / DOCX / TXT / MD files (e.g. on the university website)
  * Google Drive "share" links (the file must be shared as "Anyone with the link")
  * ordinary web pages: the readable text is extracted and stored as Markdown
"""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import unquote, urlparse

import httpx

from app import config
from app.modules.m1_documents import DocumentError, add_document

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36 AcademicQueryAssistant/1.0"
)

CONTENT_TYPE_EXT = {
    "application/pdf": ".pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "text/plain": ".txt",
    "text/markdown": ".md",
}

_DRIVE_ID = re.compile(r"drive\.google\.com/(?:file/d/|open\?id=|uc\?(?:[^#]*&)?id=)([\w-]{10,})")
_DOCS_ID = re.compile(r"docs\.google\.com/document/d/([\w-]{10,})")


def normalise_url(url: str) -> str:
    """Turn Google Drive / Google Docs share links into direct download links."""
    url = (url or "").strip()
    if not re.match(r"^https?://", url, re.I):
        raise DocumentError("Please paste a full link starting with http:// or https://")
    m = _DRIVE_ID.search(url)
    if m:
        return f"https://drive.usercontent.google.com/download?id={m.group(1)}&export=download&confirm=t"
    m = _DOCS_ID.search(url)
    if m:
        return f"https://docs.google.com/document/d/{m.group(1)}/export?format=docx"
    return url


def filename_from_headers(headers, url: str) -> str:
    cd = headers.get("content-disposition", "")
    m = re.search(r"filename\*\s*=\s*(?:UTF-8'')?([^;]+)", cd, re.I)
    if m:
        return unquote(m.group(1).strip().strip('"'))
    m = re.search(r'filename\s*=\s*"?([^";]+)"?', cd, re.I)
    if m:
        return m.group(1).strip()
    name = unquote(Path(urlparse(url).path).name)
    return name or "download"


def download(url: str) -> tuple[bytes, str, str]:
    """Download a link. Returns (data, filename, content_type)."""
    limit = config.MAX_FILE_MB * 1024 * 1024
    try:
        with httpx.Client(
            follow_redirects=True, timeout=config.IMPORT_TIMEOUT, headers={"User-Agent": USER_AGENT}
        ) as client:
            with client.stream("GET", url) as r:
                if r.status_code >= 400:
                    raise DocumentError(f"The link returned HTTP {r.status_code}. Check that it opens in a browser.")
                chunks, size = [], 0
                for chunk in r.iter_bytes():
                    size += len(chunk)
                    if size > limit:
                        raise DocumentError(f"The file is larger than the {config.MAX_FILE_MB} MB limit.")
                    chunks.append(chunk)
                ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
                return b"".join(chunks), filename_from_headers(r.headers, str(r.url)), ctype
    except httpx.HTTPError as exc:
        raise DocumentError(f"Could not download the link: {exc}") from exc


# --------------------------------------------------------------------------
# Web page -> Markdown text
# --------------------------------------------------------------------------
_NOISE = re.compile(
    r"(^|[\s_-])(header|footer|menu|navbar|nav|topbar|breadcrumb|sidebar|modal|popup|"
    r"cookie|social|carousel|slider|marquee)([\s_-]|$)",
    re.I,
)


def html_to_markdown(html: str) -> tuple[str, str]:
    """Extract (title, readable text) from an HTML page."""
    from lxml import html as lh

    doc = lh.fromstring(html)
    for el in doc.xpath("//script|//style|//noscript|//header|//footer|//nav|//form|//iframe|//svg|//button"):
        el.drop_tree()
    for el in doc.xpath("//*[@class or @id]"):
        if el.getparent() is not None and _NOISE.search(f"{el.get('class', '')} {el.get('id', '')}"):
            el.drop_tree()

    title = " ".join((doc.findtext(".//h1") or doc.findtext(".//title") or "").split())
    root = next(
        (el for el in (doc.find(".//main"), doc.find(".//article"), doc.find(".//body")) if el is not None),
        doc,
    )

    def clean(s: str) -> str:
        return " ".join((s or "").split())

    def walk(node) -> str:
        out = clean(node.text) + " " if node.text else ""
        for child in node:
            tag = child.tag.lower() if isinstance(child.tag, str) else ""
            if re.fullmatch(r"h[1-6]", tag):
                out += f"\n\n## {clean(child.text_content())}\n"
            elif tag == "tr":
                out += "\n" + " | ".join(clean(c.text_content()) for c in child)
            elif tag == "li":
                out += "\n- " + walk(child).strip()
            elif tag == "br":
                out += "\n"
            elif tag:
                block = tag in {"p", "div", "section", "article", "table", "ul", "ol", "tbody", "thead", "main"}
                out += ("\n" if block else "") + walk(child) + ("\n" if block else "")
            if child.tail:
                out += clean(child.tail) + " "
        return out

    lines, prev = [], None
    for line in walk(root).split("\n"):
        line = line.strip()
        if line and line != prev:
            lines.append(line)
        prev = line
    return title, "\n".join(lines)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:60] or "web_page"


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------
def import_from_url(url: str, category: str, title: str | None = None, description: str = "",
                    added_by: str = "") -> dict:
    if category not in config.CATEGORIES:
        raise DocumentError(f"Unknown category '{category}'.")
    source = url.strip()
    data, filename, ctype = download(normalise_url(source))

    ext = Path(filename).suffix.lower()
    looks_html = ctype in {"text/html", "application/xhtml+xml"} or data[:500].lstrip().lower().startswith(
        (b"<!doctype html", b"<html")
    )

    if ext not in config.ALLOWED_EXTENSIONS and not looks_html:
        ext = CONTENT_TYPE_EXT.get(ctype, "")
        if not ext and data[:5] == b"%PDF-":
            ext = ".pdf"
        if not ext:
            raise DocumentError(f"Unsupported file type ({ctype or 'unknown'}). Use a PDF, DOCX, TXT or MD link.")
        filename = f"{Path(filename).stem or 'download'}{ext}"

    if looks_html and ext not in config.ALLOWED_EXTENSIONS:
        if "drive.usercontent.google.com" in normalise_url(source) or "docs.google.com" in source:
            raise DocumentError(
                "Google Drive did not return the file. Make sure it is shared as 'Anyone with the link'."
            )
        page_title, text = html_to_markdown(data.decode("utf-8", errors="replace"))
        if len(text) < 200:
            raise DocumentError("The page does not contain enough readable text to index.")
        title = title or page_title
        data = f"# {title or 'Web page'}\n\nSource: {source}\n\n{text}\n".encode("utf-8")
        filename = f"{_slug(title or urlparse(source).path)}.md"

    desc = description.strip() or f"Imported from {source}"
    return add_document(filename, data, category, title=title, description=desc[:500], added_by=added_by)


# --------------------------------------------------------------------------
# Import a whole folder (knowledge_base/) described by manifest.json
# --------------------------------------------------------------------------
def _skip(path: Path) -> bool:
    name = path.name.lower()
    return (
        name.startswith((".", "_"))
        or name in {"manifest.json", "readme.md", "readme.txt"}
        or path.suffix.lower() not in config.ALLOWED_EXTENSIONS
    )


def import_folder(folder: Path | None = None, added_by: str = "") -> dict:
    """
    Add every file in the knowledge base folder, plus every link listed in its
    manifest.json, to the knowledge base. Documents already present (same
    content) are skipped, so this is safe to run again after adding new files.

    manifest.json format:
      {
        "files": {"programme/grid.pdf": {"category": "Syllabus", "title": "...", "description": "..."}},
        "links": [{"url": "https://...", "category": "Notices", "title": "..."}]
      }
    Files not listed in "files" use their sub-folder name as category when it
    matches one (e.g. knowledge_base/Syllabus/x.pdf), otherwise "Other".
    """
    import json

    folder = Path(folder or config.KNOWLEDGE_BASE_DIR)
    if not folder.exists():
        raise DocumentError(f"Folder not found: {folder}", 404)
    manifest_path = folder / "manifest.json"
    manifest = {}
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise DocumentError(f"manifest.json is not valid JSON: {exc}") from exc
    file_meta = manifest.get("files", {})

    report = {"added": [], "skipped": [], "failed": []}

    for path in sorted(p for p in folder.rglob("*") if p.is_file() and not _skip(p)):
        rel = path.relative_to(folder).as_posix()
        meta = file_meta.get(rel, {})
        category = meta.get("category") or next(
            (part for part in path.relative_to(folder).parts[:-1] if part in config.CATEGORIES), "Other"
        )
        try:
            doc = add_document(path.name, path.read_bytes(), category,
                               title=meta.get("title"), description=meta.get("description", ""),
                               added_by=added_by)
            report["added"].append({"source": rel, "title": doc["title"], "chunks": doc["num_chunks"]})
        except DocumentError as exc:
            bucket = "skipped" if exc.status_code == 409 else "failed"
            report[bucket].append({"source": rel, "reason": str(exc)})

    for link in manifest.get("links", []):
        url = link.get("url", "")
        try:
            doc = import_from_url(url, link.get("category", "Other"), link.get("title"), link.get("description", ""),
                                  added_by=added_by)
            report["added"].append({"source": url, "title": doc["title"], "chunks": doc["num_chunks"]})
        except DocumentError as exc:
            bucket = "skipped" if exc.status_code == 409 else "failed"
            report[bucket].append({"source": url, "title": link.get("title"), "reason": str(exc)})

    return report
