"""Tests for 'Add from a link' (Module 1 extension). Network calls are mocked."""
from pathlib import Path

import pytest

from app.modules import m1_web_import
from app.modules.m1_documents import DocumentError

SAMPLES = Path(__file__).resolve().parent.parent / "sample_docs"


def test_google_drive_links_become_direct_downloads():
    url = "https://drive.google.com/file/d/1eh9t8yd_o4R8r_cW0ibnZSq3MSlFshhk/view?usp=drive_link"
    assert m1_web_import.normalise_url(url) == (
        "https://drive.usercontent.google.com/download?id=1eh9t8yd_o4R8r_cW0ibnZSq3MSlFshhk&export=download&confirm=t"
    )
    assert "id=abcdefghijk" in m1_web_import.normalise_url("https://drive.google.com/open?id=abcdefghijk")
    plain = "https://www.dbuu.ac.in/academics/download/CGPA-to-percentage-conversion.pdf"
    assert m1_web_import.normalise_url(plain) == plain
    with pytest.raises(DocumentError):
        m1_web_import.normalise_url("not a link")


def test_filename_from_content_disposition():
    h = {"content-disposition": "attachment; filename=\"B.Tech CSE Syllabus.pdf\""}
    assert m1_web_import.filename_from_headers(h, "https://x/y") == "B.Tech CSE Syllabus.pdf"
    h = {"content-disposition": "attachment; filename*=UTF-8''Academic%20calendar.pdf"}
    assert m1_web_import.filename_from_headers(h, "https://x/y") == "Academic calendar.pdf"
    assert m1_web_import.filename_from_headers({}, "https://x/files/rules%201.pdf") == "rules 1.pdf"


def test_html_to_markdown_keeps_content_and_drops_navigation():
    html = """<html><head><title>T</title></head><body>
      <nav>Home | About | Login</nav><div class="top-menu">Admissions Open</div>
      <main><h1>Examination Rules</h1><p>Students need <b>75%</b> attendance.</p>
      <ul><li>Carry ID card</li><li>No phones</li></ul>
      <table><tr><td>O</td><td>10</td></tr></table></main>
      <footer>Copyright</footer></body></html>"""
    title, text = m1_web_import.html_to_markdown(html)
    assert title == "Examination Rules"
    assert "## Examination Rules" in text
    assert "Students need 75% attendance." in text
    assert "- Carry ID card" in text and "O | 10" in text
    assert "Login" not in text and "Copyright" not in text and "Admissions Open" not in text


def test_import_pdf_from_link(client, admin, monkeypatch):
    pdf = (SAMPLES / "btech_cse_semester5_syllabus.pdf").read_bytes()
    monkeypatch.setattr(m1_web_import, "download", lambda url: (pdf, "download", "application/pdf"))
    r = client.post(
        "/api/admin/import-url",
        headers=admin,
        json={"url": "https://drive.google.com/file/d/1eh9t8yd_o4R8r_cW0ibnZSq3MSlFshhk/view",
              "category": "Syllabus", "title": "Linked Syllabus"},
    )
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["file_type"] == "pdf" and doc["num_chunks"] > 0 and doc["title"] == "Linked Syllabus"
    assert doc["description"].startswith("Imported from https://drive.google.com/")
    client.delete(f"/api/documents/{doc['id']}", headers=admin)


def test_import_web_page_from_link(client, admin, monkeypatch):
    page = ("<html><body><h1>Library Rules</h1>" + "<p>Books are issued for 15 days and can be re-issued.</p>" * 10
            + "</body></html>").encode()
    monkeypatch.setattr(m1_web_import, "download", lambda url: (page, "library.php", "text/html"))
    r = client.post("/api/admin/import-url", headers=admin,
                    json={"url": "https://example.edu/library.php", "category": "Campus & Student Services"})
    assert r.status_code == 201, r.text
    assert r.json()["title"] == "Library Rules" and r.json()["file_type"] == "md"
    client.delete(f"/api/documents/{r.json()['id']}", headers=admin)


def test_private_drive_file_gives_clear_error(client, admin, monkeypatch):
    monkeypatch.setattr(m1_web_import, "download", lambda url: (b"<!DOCTYPE html><html>Sign in</html>", "x", "text/html"))
    r = client.post("/api/admin/import-url", headers=admin,
                    json={"url": "https://drive.google.com/file/d/1aaaaaaaaaaaa/view", "category": "Notices"})
    assert r.status_code == 400 and "Anyone with the link" in r.json()["detail"]


def test_import_requires_admin(client):
    r = client.post("/api/admin/import-url", json={"url": "https://x.y/a.pdf", "category": "Notices"})
    assert r.status_code == 401


def test_import_folder_with_manifest_and_links(client, admin, monkeypatch, tmp_path):
    import json
    from app import config

    (tmp_path / "rules").mkdir()
    (tmp_path / "rules" / "exam.md").write_text("# Exam rules\n\n" + "Students must carry the admit card to every examination. " * 12)
    (tmp_path / "Notices").mkdir()
    (tmp_path / "Notices" / "holiday.txt").write_text("HOLIDAY NOTICE\n" + "The university remains closed on 8 November 2026 for Diwali. " * 8)
    (tmp_path / "README.md").write_text("not a knowledge document")
    (tmp_path / "manifest.json").write_text(json.dumps({
        "files": {"rules/exam.md": {"category": "Examination Rules", "title": "Folder Exam Rules"}},
        "links": [{"url": "https://example.edu/fees.pdf", "category": "Fees & Scholarships", "title": "Linked Fees"}],
    }))
    pdf = (SAMPLES / "btech_cse_semester5_syllabus.pdf").read_bytes() + b"\n% folder-test"
    monkeypatch.setattr(m1_web_import, "download", lambda url: (pdf, "fees.pdf", "application/pdf"))
    monkeypatch.setattr(config, "KNOWLEDGE_BASE_DIR", tmp_path)

    report = client.post("/api/admin/import-folder", headers=admin).json()
    titles = {a["title"] for a in report["added"]}
    assert {"Folder Exam Rules", "holiday", "Linked Fees"} <= titles, report
    assert report["failed"] == []
    docs = {d["title"]: d for d in client.get("/api/documents").json()}
    assert docs["holiday"]["category"] == "Notices"            # category from sub-folder name
    assert docs["Folder Exam Rules"]["category"] == "Examination Rules"

    again = client.post("/api/admin/import-folder", headers=admin).json()
    assert again["added"] == [] and len(again["skipped"]) == 3  # safe to run twice

    for t in ("Folder Exam Rules", "holiday", "Linked Fees"):
        client.delete(f"/api/documents/{docs[t]['id']}", headers=admin)
