"""
MODULE 2 - Document Processing and Chunking
===========================================
Extracts text from an academic document, cleans it, and splits it into
smaller overlapping chunks that are suitable for semantic retrieval.

Pipeline (Figure 4.3 of the synopsis):
    file  ->  extract text (per page)  ->  clean & normalise  ->  overlapping chunks

Supported formats: PDF, DOCX, TXT, MD
"""
from __future__ import annotations

import logging
import re
import shutil
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app import config

log = logging.getLogger(__name__)


class ProcessingError(Exception):
    """Raised when a document cannot be turned into usable text."""


@dataclass
class Chunk:
    index: int           # position of the chunk inside its document
    text: str            # cleaned chunk text
    page: int | None     # 1-based page number (None for formats without pages)


@dataclass
class ProcessedDocument:
    num_pages: int
    chunks: list[Chunk]
    ocr_pages: int = 0            # pages whose text came from OCR (scanned pages)
    ocr_engine: str | None = None


# --------------------------------------------------------------------------
# Step 1: text extraction
# --------------------------------------------------------------------------
def extract_pages(path: Path) -> list[str]:
    """Return the raw text of the document as a list of pages."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        return _extract_pdf(path)
    if ext == ".docx":
        return [_extract_docx(path)]
    if ext in {".txt", ".md"}:
        return [_read_text_file(path)]
    raise ProcessingError(f"Unsupported file type: {ext}")


def _extract_pdf(path: Path) -> list[str]:
    from pypdf import PdfReader

    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as exc:  # noqa: BLE001
                raise ProcessingError("The PDF is password protected.") from exc
        return [(page.extract_text() or "") for page in reader.pages]
    except ProcessingError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ProcessingError(f"Could not read the PDF file: {exc}") from exc


def _extract_docx(path: Path) -> str:
    import docx

    try:
        document = docx.Document(str(path))
    except Exception as exc:  # noqa: BLE001
        raise ProcessingError(f"Could not read the DOCX file: {exc}") from exc

    parts: list[str] = []
    # Walk paragraphs and tables in the order they appear in the document.
    blocks = (
        document.iter_inner_content()
        if hasattr(document, "iter_inner_content")
        else [*document.paragraphs, *document.tables]
    )
    for block in blocks:
        if hasattr(block, "rows"):
            # Tables (timetables, grade tables, fee tables...) are common in academic
            # documents, so each row is kept as "cell | cell | cell".
            rows = []
            for row in block.rows:
                cells = [c.text.strip() for c in row.cells]
                # merged cells repeat their text; drop consecutive duplicates
                deduped = [c for i, c in enumerate(cells) if i == 0 or c != cells[i - 1]]
                if any(deduped):
                    rows.append(" | ".join(deduped))
            if rows:
                parts.append("\n".join(rows))
            continue
        text = block.text.strip()
        if not text:
            continue
        style = (block.style.name if block.style is not None else "") or ""
        if style.startswith(("Heading", "Title")):
            text = f"## {text}"          # mark headings so chunks know their section
        parts.append(text)
    return "\n\n".join(parts)


def _read_text_file(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8", "utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ProcessingError("Could not decode the text file.")


# --------------------------------------------------------------------------
# Step 1b: OCR for scanned pages (no text layer)
# --------------------------------------------------------------------------
def order_vision_lines(items: list) -> str:
    """
    Put Apple Vision results into reading order. Each item is
    (text, confidence, [x, y, w, h]) with coordinates from 0 to 1 measured
    from the BOTTOM-left of the page. Items on the same visual line are joined.
    """
    boxes = [(t, b[0], b[1] + b[3] / 2, b[3]) for t, _c, b in items if str(t).strip()]
    if not boxes:
        return ""
    heights = sorted(h for *_, h in boxes)
    tolerance = max(heights[len(heights) // 2] * 0.6, 0.004)
    boxes.sort(key=lambda b: -b[2])                       # top of page first
    lines, current, current_y = [], [], None
    for text, x, cy, _h in boxes:
        if current and abs(cy - current_y) > tolerance:
            lines.append(current)
            current = []
        if not current:
            current_y = cy
        current.append((x, text))
    lines.append(current)
    return "\n".join(" ".join(t for _x, t in sorted(line)) for line in lines)


def _vision_ocr(image) -> str:
    from ocrmac.ocrmac import text_from_image

    return order_vision_lines(text_from_image(image, recognition_level="accurate"))


def _tesseract_ocr(image) -> str:
    import pytesseract

    return pytesseract.image_to_string(image)


def ocr_engine():
    """Return (name, ocr_function) for the first available OCR engine, or None."""
    if not config.OCR_ENABLED:
        return None
    if sys.platform == "darwin":
        try:
            import ocrmac.ocrmac  # noqa: F401
            return "Apple Vision", _vision_ocr
        except Exception:  # noqa: BLE001 - not installed / not available
            pass
    try:
        import pytesseract  # noqa: F401

        if shutil.which("tesseract"):
            return "Tesseract", _tesseract_ocr
    except ImportError:
        pass
    return None


def ocr_pdf_pages(path: Path, page_numbers: list[int]) -> tuple[dict[int, str], str]:
    """OCR the given 0-based page numbers of a PDF. Returns ({page: text}, engine name)."""
    engine = ocr_engine()
    if engine is None:
        raise ProcessingError(
            "No text could be extracted. This looks like a scanned (image-only) PDF and no OCR "
            "engine is installed. On a Mac run: venv/bin/pip install ocrmac pypdfium2 ; on Windows/"
            "Linux install Tesseract and run: pip install pytesseract pypdfium2"
        )
    if len(page_numbers) > config.OCR_MAX_PAGES:
        raise ProcessingError(
            f"This scanned PDF has {len(page_numbers)} image-only pages; OCR is limited to "
            f"{config.OCR_MAX_PAGES} pages (OCR_MAX_PAGES in .env)."
        )
    try:
        import pypdfium2 as pdfium
    except ImportError as exc:
        raise ProcessingError("OCR needs the 'pypdfium2' package: pip install pypdfium2") from exc

    name, run = engine
    results = {}
    pdf = pdfium.PdfDocument(str(path))
    try:
        for n in page_numbers:
            page = pdf[n]
            image = page.render(scale=2.5).to_pil()       # about 180 dpi
            try:
                results[n] = run(image) or ""
            finally:
                page.close()
    except ProcessingError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ProcessingError(f"OCR failed ({name}): {exc}") from exc
    finally:
        pdf.close()
    log.info("OCR (%s) recognised text on %d page(s) of %s", name, len(results), path.name)
    return results, name


def remove_repeated_lines(pages: list[str]) -> list[str]:
    """
    Remove running headers/footers: short lines that repeat on most pages
    (e.g. "Programs Academic Information | 2024-28" or "Page 3 of 22").
    In lines that mention "page", numbers are ignored so "Page 3 of 22" and
    "Page 4 of 22" count as the same footer.
    """
    if len(pages) < 4:
        return pages

    def key(line: str) -> str:
        k = " ".join(line.split()).lower()
        return re.sub(r"\d+", "#", k) if "page" in k else k

    counts: dict[str, int] = {}
    for page in pages:
        for k in {key(ln) for ln in page.splitlines() if ln.strip()}:
            counts[k] = counts.get(k, 0) + 1
    threshold = max(3, int(len(pages) * 0.6))
    repeated = {k for k, n in counts.items() if n >= threshold and len(k) <= 120}
    if not repeated:
        return pages
    return ["\n".join(ln for ln in page.splitlines() if key(ln) not in repeated) for page in pages]


# --------------------------------------------------------------------------
# Step 2: cleaning / normalisation
# --------------------------------------------------------------------------
_PAGE_NUMBER_LINE = re.compile(
    r"^\s*(page\s*\d+(\s*(of|/)\s*\d+)?|[-–—]?\s*\d{1,4}\s*[-–—]?)\s*$", re.IGNORECASE
)
_SENTENCE_END = re.compile(r"[.!?:;)\]|]$")


def clean_text(text: str, wrapped_lines: bool = False) -> str:
    """
    Basic cleaning that makes extracted text consistent for embedding.
    wrapped_lines=True is used for PDFs, where long lines are visual line-wraps
    of one paragraph and should be joined back together.
    """
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("­", "")                       # soft hyphens
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)             # exam-\nination -> examination
    text = re.sub(r"[ \t ]+", " ", text)                # collapse spaces/tabs

    lines = [ln.strip() for ln in text.split("\n")]
    lines = [ln for ln in lines if not _PAGE_NUMBER_LINE.match(ln)]  # drop "Page 3 of 10"
    lines = [ln for ln in lines if len(ln) != 1 or ln.isdigit()]     # drop stray 1-char lines

    # Re-join lines that a PDF broke in the middle of a sentence.
    merged: list[str] = []
    for line in lines:
        if (
            merged
            and line
            and merged[-1]
            and not _SENTENCE_END.search(merged[-1])
            and not merged[-1].startswith("#")
            and (line[0].islower() or (wrapped_lines and len(merged[-1]) >= 70))
        ):
            merged[-1] = f"{merged[-1]} {line}"
        else:
            merged.append(line)

    text = "\n".join(merged)
    text = re.sub(r"\n{3,}", "\n\n", text)                   # max one blank line
    return text.strip()


# --------------------------------------------------------------------------
# Step 3: chunking
# --------------------------------------------------------------------------
def get_splitter() -> RecursiveCharacterTextSplitter:
    # Tries to split on paragraphs first, then lines, then sentences, then words,
    # so chunks end at natural boundaries whenever possible.
    return RecursiveCharacterTextSplitter(
        chunk_size=config.CHUNK_SIZE,
        chunk_overlap=config.CHUNK_OVERLAP,
        separators=["\n\n", "\n", ". ", "; ", ", ", " ", ""],
        add_start_index=True,
    )


_STRUCTURAL_HEADING = re.compile(
    r"^(section|semester|unit|chapter|module|part|annexure|appendix)\s*[-–—:.]?\s*([0-9]{1,2}|[ivx]{1,5})\b",
    re.IGNORECASE,
)


def _is_heading(line: str, next_line: str) -> bool:
    """Heuristic: is this line a section heading?"""
    line = line.strip()
    if line.startswith("#"):
        return True
    if len(line) <= 90 and _STRUCTURAL_HEADING.match(line):
        return True                                   # "Semester – 05", "Unit IV", "Section 3: ..."
    if not (3 <= len(line) <= 90) or line.endswith((".", ",", ";", ":")):
        return False
    letters = [c for c in line if c.isalpha()]
    if len(letters) < 4:
        return False
    if sum(c.isupper() for c in letters) / len(letters) > 0.7 and len(line.split()) >= 2:
        return True                                   # ALL-CAPS heading
    return ": " not in line and len(next_line.strip()) >= 90   # short line before a paragraph


def _find_headings(text: str) -> list[tuple[int, str]]:
    """Return [(char offset, heading text)] for every heading line in `text`."""
    headings, offset = [], 0
    lines = text.split("\n")
    for i, line in enumerate(lines):
        nxt = next((ln for ln in lines[i + 1:] if ln.strip()), "")
        if line.strip() and _is_heading(line, nxt):
            headings.append((offset, line.strip().lstrip("#").strip()))
        offset += len(line) + 1
    return headings


def chunk_pages(pages: list[str], has_pages: bool) -> list[Chunk]:
    """
    Split cleaned pages into overlapping chunks and remember each chunk's page.
    A chunk that starts in the middle of a section is prefixed with that section's
    heading, e.g. "[Section: BCS501 Database Management Systems]", so a passage
    about "Unit IV" still says which course it belongs to.
    """
    full_text = ""
    page_starts: list[tuple[int, int]] = []   # (char offset, page number)
    for page_no, page_text in enumerate(pages, start=1):
        if not page_text:
            continue
        if full_text:
            full_text += "\n\n"
        page_starts.append((len(full_text), page_no))
        full_text += page_text

    if not full_text.strip():
        return []

    headings = _find_headings(full_text)
    docs = get_splitter().create_documents([full_text])
    chunks: list[Chunk] = []
    for d in docs:
        text = d.page_content.strip()
        if len(text) < 20:          # skip tiny fragments (stray headings, etc.)
            continue
        start = d.metadata.get("start_index", 0)

        page = None
        if has_pages:
            for offset, page_no in page_starts:
                if offset <= start:
                    page = page_no
                else:
                    break

        section = None
        for offset, heading in headings:
            if offset <= start:
                section = heading
            else:
                break
        first_line = text.split("\n", 1)[0].lstrip("#").strip()
        if section and first_line != section:
            text = f"[Section: {section}]\n{text}"

        chunks.append(Chunk(index=len(chunks), text=text, page=page))
    return chunks


# --------------------------------------------------------------------------
# Public entry point
# --------------------------------------------------------------------------
def process_file(path: Path) -> ProcessedDocument:
    raw_pages = extract_pages(path)
    is_pdf = path.suffix.lower() == ".pdf"
    ocr_pages, ocr_name = 0, None
    if is_pdf:
        # Scanned pages have no text layer: recognise their text with OCR.
        empty = [i for i, p in enumerate(raw_pages) if len((p or "").strip()) < 20]
        if empty and config.OCR_ENABLED:
            try:
                recognised, ocr_name = ocr_pdf_pages(path, empty)
                for i, text in recognised.items():
                    raw_pages[i] = text
                ocr_pages = sum(1 for t in recognised.values() if t.strip())
            except ProcessingError:
                if len(empty) == len(raw_pages):   # nothing readable at all -> report why
                    raise
                log.warning("OCR unavailable; skipped %d scanned page(s) in %s", len(empty), path.name)
        raw_pages = remove_repeated_lines(raw_pages)
    cleaned = [clean_text(p, wrapped_lines=is_pdf) for p in raw_pages]

    if not any(cleaned):
        if is_pdf:
            raise ProcessingError(
                "No text could be extracted, even with OCR. The scan may be blank or too unclear; "
                "please upload a clearer or text-based PDF."
            )
        raise ProcessingError("The document is empty.")

    has_pages = path.suffix.lower() == ".pdf"
    chunks = chunk_pages(cleaned, has_pages=has_pages)
    if not chunks:
        raise ProcessingError("The document does not contain enough text to index.")
    return ProcessedDocument(
        num_pages=len(raw_pages) if has_pages else 0, chunks=chunks,
        ocr_pages=ocr_pages, ocr_engine=ocr_name,
    )
