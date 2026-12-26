"""Read-only online demo (Vercel) and per-visitor counting behind a proxy."""
from app import config, ratelimit
from app.ratelimit import QuestionLimiter


def test_demo_mode_blocks_staff_but_not_students(client, monkeypatch):
    monkeypatch.setattr(config, "DEMO_READ_ONLY", True)
    r = client.post("/api/auth/login", json={"username": "admin", "password": "whatever-123"})
    assert r.status_code == 403 and "read-only" in r.json()["detail"]
    assert client.get("/api/admin/queries", headers={"Authorization": "Bearer x"}).status_code == 403
    assert client.post("/api/chat", json={"question": "hello"}).status_code == 200
    assert client.get("/api/documents").status_code == 200
    assert client.get("/api/health").json()["demo_read_only"] is True


def test_visitors_counted_by_forwarded_address(client, monkeypatch):
    monkeypatch.setattr(config, "TRUST_PROXY_HEADERS", True)
    monkeypatch.setattr(ratelimit, "limiter", QuestionLimiter(per_minute=1, per_day=0))
    first = {"X-Forwarded-For": "203.0.113.5, 10.0.0.1"}
    assert client.post("/api/chat", json={"question": "hi"}, headers=first).status_code == 200
    assert client.post("/api/chat", json={"question": "hi"}, headers=first).status_code == 429
    other = {"X-Forwarded-For": "198.51.100.7"}
    assert client.post("/api/chat", json={"question": "hi"}, headers=other).status_code == 200
