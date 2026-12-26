"""Hybrid (keyword + semantic) search and the staff analytics dashboard."""
from app.modules import m4_retrieval

CREDITS = (
    b"PROGRAMME STRUCTURE\nSemester-wise distribution of courses for the B.Tech programme.\n\n"
    b"Total credits of the programme: 165. Students must earn all 165 credits to graduate."
)
HOSTEL = b"HOSTEL\nRooms are allotted on a first come first served basis. The warden decides room changes."


def upload(client, admin, name, data, category="Syllabus", title=""):
    return client.post("/api/documents", headers=admin, files={"file": (name, data)},
                       data={"category": category, "title": title})


def test_keyword_tokens_normalise_numbered_terms():
    assert m4_retrieval.keyword_tokens("5th sem subjects") == ["semester", "5", "subjects"]
    assert m4_retrieval.keyword_tokens("Semester - V") == ["semester", "5"]


def test_hybrid_scores_exact_words(client, admin):
    assert upload(client, admin, "credits.txt", CREDITS, title="Programme Grid").status_code == 201
    assert upload(client, admin, "hostel.txt", HOSTEL, category="Fees & Scholarships", title="Hostel").status_code == 201

    scores = m4_retrieval._keyword_index.scores("total credits programme", top_n=5)
    assert scores and max(scores.values()) == 1.0          # scaled so the best match is 1

    chunks, _ = m4_retrieval.retrieve("total credits of the programme", min_score=0.0, hybrid=True)
    assert chunks[0].title == "Programme Grid"
    assert chunks[0].keyword > 0
    plain, _ = m4_retrieval.retrieve("total credits of the programme", min_score=0.0, hybrid=False)
    assert all(c.keyword == 0 for c in plain)


def test_numbered_questions_skip_keyword_scores(client, admin):
    # Keyword scores cannot tell semesters apart, so a question naming one leaves the order to re-ranking.
    chunks, _ = m4_retrieval.retrieve("what are the credits of semester 5 of the programme", min_score=0.0, hybrid=True)
    assert chunks and all(c.keyword == 0 for c in chunks)


def test_keyword_index_follows_document_changes(client, admin):
    r = upload(client, admin, "drone.txt", b"DRONE CLUB\nThe drone club meets every Friday in lab 1022.",
               category="Campus & Student Services", title="Drone Club")
    assert any(m4_retrieval._keyword_index.scores("drone club friday", 3))
    client.delete(f"/api/documents/{r.json()['id']}", headers=admin)
    assert not m4_retrieval._keyword_index.scores("drone", 3)


def test_admin_search_shows_keyword_scores(client, admin):
    r = client.get("/api/admin/search", headers=admin, params={"q": "total credits", "k": 3}).json()
    assert "keyword" in r["results"][0]


def test_analytics_dashboard(client, admin):
    client.post("/api/chat", json={"question": "What are the total credits of the programme?"})
    client.post("/api/chat", json={"question": "Who won the cricket world cup in 1983?"})
    client.post("/api/chat", json={"question": "hi"})                       # small talk is not counted

    assert client.get("/api/admin/analytics").status_code == 401
    d = client.get("/api/admin/analytics", headers=admin, params={"days": 7, "tz": 330}).json()
    assert len(d["daily"]) == 7
    t = d["totals"]
    assert t["questions"] == t["answered"] + t["not_found"] >= 2
    assert sum(day["answered"] + day["not_found"] for day in d["daily"]) == t["questions"]
    assert sum(d["hours"]) == t["questions"]
    assert any(u["question"].startswith("Who won the cricket") for u in d["unanswered"])
    assert any(tp["category"] == "Syllabus" for tp in d["topics"])
    assert d["top_documents"][0]["count"] >= 1
