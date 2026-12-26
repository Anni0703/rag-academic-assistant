"""End-to-end tests of the REST API (Modules 1, 3, 4, 5 through FastAPI)."""
from app import config
from app.modules import m5_generation

ATTENDANCE = (
    b"ATTENDANCE RULES\nStudents must have at least 75 percent attendance in every course to "
    b"appear in the end semester examination. A shortfall of up to 10 percent can be condoned "
    b"on medical grounds by the Dean."
)
FEES = b"FEE NOTICE\nThe last date to pay the semester fee is 30 November 2026. A late fine applies."


def upload(client, admin, name, data, category="Examination Rules", title=""):
    return client.post(
        "/api/documents",
        headers=admin,
        files={"file": (name, data)},
        data={"category": category, "title": title},
    )


def test_health(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["llm"]["ready"] is False      # LLM_PROVIDER=none in tests


def test_upload_requires_admin(client):
    r = client.post("/api/documents", files={"file": ("a.txt", ATTENDANCE)}, data={"category": "Notices"})
    assert r.status_code == 401


def test_upload_validation(client, admin):
    assert upload(client, admin, "virus.exe", b"abc").status_code == 400
    assert upload(client, admin, "empty.txt", b"").status_code == 400
    assert upload(client, admin, "a.txt", ATTENDANCE, category="Nope").status_code == 400


def test_full_document_lifecycle_and_chat(client, admin):
    r = upload(client, admin, "attendance.txt", ATTENDANCE, title="Attendance Rules")
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["num_chunks"] >= 1

    # duplicates are rejected
    assert upload(client, admin, "copy.txt", ATTENDANCE).status_code == 409

    # grounded answer (extractive mode because no LLM is configured in tests)
    res = client.post("/api/chat", json={"question": "What attendance is needed for the end semester examination?"}).json()
    assert res["mode"] == "extractive"
    assert res["grounded"] is True
    assert res["sources"][0]["title"] == "Attendance Rules"
    assert "75 percent" in res["sources"][0]["text"]

    # category filter excludes other categories
    res = client.post(
        "/api/chat",
        json={"question": "What attendance is needed for the end semester examination?", "category": "Syllabus"},
    ).json()
    assert res["mode"] == "not_found"

    # metadata update keeps the document searchable
    r = client.patch(f"/api/documents/{doc['id']}", headers=admin, data={"title": "Attendance Policy"})
    assert r.json()["title"] == "Attendance Policy"

    # replace the file with a new version
    r = client.patch(f"/api/documents/{doc['id']}", headers=admin, files={"file": ("fees.txt", FEES)})
    assert r.status_code == 200
    res = client.post("/api/chat", json={"question": "What is the last date to pay the semester fee?"}).json()
    assert "30 November 2026" in res["sources"][0]["text"]

    # delete removes vectors too
    before = client.get("/api/health").json()["knowledge_base"]["vectors"]
    assert client.delete(f"/api/documents/{doc['id']}", headers=admin).status_code == 200
    after = client.get("/api/health").json()["knowledge_base"]
    assert after["vectors"] == before - doc["num_chunks"] or after["vectors"] == after["chunks"]
    assert after["vectors"] == after["chunks"]


def test_small_talk_and_validation(client):
    assert client.post("/api/chat", json={"question": "hello"}).json()["mode"] == "small_talk"
    assert client.post("/api/chat", json={"question": " "}).status_code == 400
    assert client.post("/api/chat", json={"question": "x" * 2000}).status_code == 400


def test_not_found_when_nothing_relevant(client, admin):
    upload(client, admin, "fees2.txt", FEES + b" Extra.", category="Notices")
    res = client.post("/api/chat", json={"question": "zebra giraffe safari photography"}).json()
    assert res["mode"] == "not_found"
    assert res["sources"] == []
    assert res["answer"] == m5_generation.NOT_FOUND_MESSAGE


def test_llm_failure_falls_back_to_passages(client, admin, monkeypatch):
    upload(client, admin, "att2.txt", ATTENDANCE + b" Version two.")
    monkeypatch.setattr(config, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(config, "LLM_API_KEY", "dummy")
    monkeypatch.setattr(config, "LLM_BASE_URL", "http://127.0.0.1:9/v1")   # nothing listens here
    monkeypatch.setattr(config, "LLM_TIMEOUT", 3)
    monkeypatch.setattr(m5_generation, "_llm", None)
    res = client.post("/api/chat", json={"question": "What attendance is needed for the end semester examination?"}).json()
    assert res["mode"] == "extractive"
    assert res["warning"].startswith("LLM error")
    assert res["sources"]
    monkeypatch.setattr(m5_generation, "_llm", None)


def test_reindex_and_query_log(client, admin):
    r = client.post("/api/admin/reindex", headers=admin).json()
    assert r["failed"] == []
    assert r["vectors"] == r["chunks"]
    log = client.get("/api/admin/queries", headers=admin).json()
    assert log["stats"]["total"] >= 1
    assert client.get("/api/admin/queries").status_code == 401


def test_admin_login(client):
    assert client.post("/api/auth/login", json={"username": "admin", "password": "wrong"}).status_code == 401
    body = client.post("/api/auth/login", json={"username": "admin", "password": "test-pass"}).json()
    assert body["token"] and body["user"]["role"] == "admin"


def test_feedback_is_saved_and_counted(client, admin):
    res = client.post("/api/chat", json={"question": "hello"}).json()
    assert res["query_id"]
    assert client.post("/api/feedback", json={"query_id": res["query_id"], "helpful": True}).json() == {"ok": True}
    assert client.post("/api/feedback", json={"query_id": 999999, "helpful": False}).status_code == 404
    log = client.get("/api/admin/queries", headers=admin).json()
    assert log["stats"]["helpful"] >= 0
    assert any(q["id"] == res["query_id"] and q["feedback"] == 1 for q in log["recent"])


def test_passage_ending_on_heading_brings_next_passage(client, admin):
    from app.database import get_conn
    from app.modules import m4_retrieval

    grid = ("Semester 04 Total Credits 21\n" + "Internship after semester four, evaluated later. " * 25
            + "\nSemester – 05 Total Credits:23\n\n" + "24CSE301 Object Oriented Analysis and Design PC 3. " * 25)
    r = upload(client, admin, "grid.txt", grid.encode(), category="Syllabus", title="Grid")
    assert r.status_code == 201, r.text
    doc_id = r.json()["id"]
    with get_conn() as conn:
        rows = conn.execute("SELECT id, chunk_index, text FROM chunks WHERE document_id=? ORDER BY chunk_index", (doc_id,)).fetchall()
    first = next(r for r in rows if r["text"].rstrip().endswith("Credits:23"))
    hit = m4_retrieval.RetrievedChunk(first["id"], doc_id, "Grid", "Syllabus", "grid.txt", "txt", None,
                                      first["text"], 0.6, chunk_index=first["chunk_index"])
    out = m4_retrieval.expand_with_neighbours([hit])
    assert len(out) == 2 and out[1].expanded and out[1].chunk_index == first["chunk_index"] + 1
    assert "24CSE301" in out[1].text

    res = client.get("/api/admin/search", params={"q": "semester 5 courses"}, headers=admin)
    assert res.status_code == 200 and res.json()["results"]
    assert client.get("/api/admin/search", params={"q": "x y"}).status_code == 401


def test_gpt_oss_citations_are_normalised():
    from app.modules.m5_generation import normalise_citations

    assert normalise_citations("Up to 25 %【1】 and more【2†L3-L5】.") == "Up to 25 %[1] and more[2]."
    assert normalise_citations("See ［3］ and [1, 2].") == "See [3] and [1][2]."


def test_semester_number_reranking(client, admin):
    from app.modules import m4_retrieval

    refs = m4_retrieval.structural_refs("What subjects are in the 5th sem?")
    assert refs == {"semester": {5}}
    assert m4_retrieval.ref_adjustment(refs, "Semester – 05 Total Credits:23 OOAD") == m4_retrieval.REF_MATCH_BOOST
    assert m4_retrieval.ref_adjustment(refs, "Semester – 01 Total Credits:24 Maths") == -m4_retrieval.REF_MISMATCH_PENALTY
    toc = "Semester 01 6 Semester 02 7 Semester 03 8 Semester 04 8 Semester 05 9"
    assert m4_retrieval.ref_adjustment(refs, toc) == m4_retrieval.REF_LIST_BOOST
    assert m4_retrieval.ref_adjustment({}, toc) == 0.0

    table = "Semester – {n} Total Credits\nCourse list for B.Tech CSE: {courses}."
    upload(client, admin, "s1.txt", table.format(n="01", courses="Engineering Mathematics, Physics").encode(),
           category="Syllabus", title="Semester 1 courses")
    upload(client, admin, "s5.txt", table.format(n="V", courses="Data Mining, Full Stack Development").encode(),
           category="Syllabus", title="Grid page 11")
    chunks, _ = m4_retrieval.retrieve("Which subjects are in fifth semester of B.Tech CSE?", category="Syllabus")
    assert chunks[0].title == "Grid page 11" and chunks[0].boost > 0


def test_next_passage_about_other_semester_is_not_added(client, admin):
    from app.database import get_conn
    from app.modules import m4_retrieval

    text = ("Semester – 05 Total Credits:23\n" + "24CSE301 Object Oriented Analysis and Design PC 3. " * 25
            + "\nSemester – 06 Total Credits:22\n\n" + "24CSE351 Compiler Design PC 3. " * 30)
    doc_id = upload(client, admin, "g56.txt", text.encode(), category="Syllabus", title="G56").json()["id"]
    with get_conn() as conn:
        rows = conn.execute("SELECT id, chunk_index, text FROM chunks WHERE document_id=? ORDER BY chunk_index", (doc_id,)).fetchall()
    first = next(r for r in rows if r["text"].rstrip().endswith("Credits:22"))
    hit = m4_retrieval.RetrievedChunk(first["id"], doc_id, "G56", "Syllabus", "g56.txt", "txt", None,
                                      first["text"], 0.6, chunk_index=first["chunk_index"])
    assert len(m4_retrieval.expand_with_neighbours([hit], {"semester": {5}})) == 1
    assert len(m4_retrieval.expand_with_neighbours([hit], {"semester": {6}})) == 2
    assert len(m4_retrieval.expand_with_neighbours([hit])) == 2
