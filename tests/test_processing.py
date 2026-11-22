"""Unit tests for Module 2 (processing and chunking)."""
from pathlib import Path

import pytest

from app.modules.m2_processing import ProcessingError, chunk_pages, clean_text, process_file

SAMPLES = Path(__file__).resolve().parent.parent / "sample_docs"


def test_clean_text_fixes_hyphenation_and_page_numbers():
    raw = "The exam-\nination rules\nPage 3 of 10\napply to   all students.\n\n\n\nNext."
    cleaned = clean_text(raw)
    assert "examination" in cleaned
    assert "Page 3" not in cleaned
    assert "rules apply to all students." in cleaned     # broken line re-joined
    assert "\n\n\n" not in cleaned


def test_chunks_overlap_and_keep_page_numbers():
    pages = [("Attendance rules. " * 60).strip(), ("Grading rules. " * 60).strip()]
    chunks = chunk_pages(pages, has_pages=True)
    assert len(chunks) >= 3
    assert chunks[0].page == 1
    assert chunks[-1].page == 2
    assert all(len(c.text) <= 1100 for c in chunks)


def test_section_heading_is_carried_into_later_chunks():
    body = "This unit covers transactions, ACID properties and concurrency control in detail. " * 25
    chunks = chunk_pages([f"## Unit IV Transaction Processing\n\n{body}"], has_pages=False)
    assert len(chunks) > 1
    assert chunks[1].text.startswith("[Section: Unit IV Transaction Processing]")


@pytest.mark.parametrize("name", sorted(p.name for p in SAMPLES.iterdir()))
def test_all_sample_formats_are_processed(name):
    result = process_file(SAMPLES / name)
    assert result.chunks, f"no chunks for {name}"
    assert all(c.text.strip() for c in result.chunks)


def test_pdf_chunks_have_pages():
    result = process_file(SAMPLES / "btech_cse_semester5_syllabus.pdf")
    assert result.num_pages >= 3
    assert all(c.page for c in result.chunks)


def test_docx_table_is_extracted_in_order():
    result = process_file(SAMPLES / "examination_and_evaluation_rules.docx")
    text = "\n".join(c.text for c in result.chunks)
    assert "A+ (Excellent) | 9" in text
    assert text.index("Grading System") < text.index("A+ (Excellent)") < text.index("SGPA")


def test_empty_text_file_is_rejected(tmp_path):
    f = tmp_path / "empty.txt"
    f.write_text("   \n  ")
    with pytest.raises(ProcessingError):
        process_file(f)


def test_repeated_headers_and_footers_are_removed():
    from app.modules.m2_processing import remove_repeated_lines
    pages = [f"Programs Academic Information | 2024-28\nSemester {i} courses list\nPage {i} of 6" for i in range(1, 7)]
    cleaned = remove_repeated_lines(pages)
    assert all("Programs Academic Information" not in p for p in cleaned)
    assert all("Page" not in p for p in cleaned)
    assert "Semester 3 courses list" in cleaned[2]


def test_semester_lines_are_section_headings():
    body = "1 24CSE301 Object Oriented Analysis and Design PC 3 3 0 0 3\n" * 30
    chunks = chunk_pages([f"Semester – 05 Total Credits:23\n{body}"], has_pages=False)
    assert len(chunks) > 1
    assert chunks[1].text.startswith("[Section: Semester – 05 Total Credits:23]")


def test_vision_results_are_put_in_reading_order():
    from app.modules.m2_processing import order_vision_lines
    # (text, confidence, [x, y, w, h]) with y measured from the bottom of the page
    items = [
        ("Total Credits: 23", 0.9, [0.6, 0.90, 0.2, 0.02]),
        ("Semester - 05", 0.9, [0.1, 0.90, 0.2, 0.02]),
        ("24CSE301 Full Stack Development", 0.9, [0.1, 0.80, 0.5, 0.02]),
        ("3", 0.9, [0.8, 0.801, 0.02, 0.02]),
    ]
    assert order_vision_lines(items) == "Semester - 05 Total Credits: 23\n24CSE301 Full Stack Development 3"


def test_scanned_pdf_pages_use_ocr(monkeypatch, tmp_path):
    pdfium = pytest.importorskip("pypdfium2")
    from PIL import Image
    from app.modules import m2_processing

    scan = tmp_path / "scan.pdf"
    Image.new("RGB", (600, 800), "white").save(scan)          # one image-only page
    monkeypatch.setattr(m2_processing, "ocr_engine",
                        lambda: ("Fake OCR", lambda img: "NOTICE\nThe university will remain closed on 8 November 2026 for Diwali."))
    result = m2_processing.process_file(scan)
    assert result.ocr_pages == 1 and result.ocr_engine == "Fake OCR"
    assert "closed on 8 November 2026" in result.chunks[0].text


def test_scanned_pdf_without_ocr_engine_explains_how_to_install(monkeypatch, tmp_path):
    pytest.importorskip("pypdfium2")
    from PIL import Image
    from app.modules import m2_processing

    scan = tmp_path / "scan.pdf"
    Image.new("RGB", (600, 800), "white").save(scan)
    monkeypatch.setattr(m2_processing, "ocr_engine", lambda: None)
    with pytest.raises(ProcessingError, match="ocrmac"):
        m2_processing.process_file(scan)


def test_numbered_terms_are_normalised_for_embedding():
    from app.modules.m3_vector_store import normalize_for_embedding as n
    assert n("Semester – 05 Total Credits:23") == "Semester 5 Total Credits:23"
    assert n("5th sem subjects") == "semester 5 subjects"
    assert n("fifth semester subjects") == "semester 5 subjects"
    assert n("Unit IV Transaction Processing") == "Unit 4 Transaction Processing"
    assert n("call 0135 2694241 before 05 Nov 2026") == "call 0135 2694241 before 05 Nov 2026"


def test_reasoning_options_for_groq_models():
    from app.modules.m5_generation import reasoning_options

    assert reasoning_options("groq", "openai/gpt-oss-120b") == {"reasoning_effort": "low", "include_reasoning": False}
    assert reasoning_options("ollama", "gpt-oss:20b") == {"reasoning_effort": "low"}
    assert reasoning_options("groq", "qwen/qwen3.8-27b") == {"reasoning_format": "hidden"}
    assert reasoning_options("gemini", "gemini-3.8-flash") == {}
