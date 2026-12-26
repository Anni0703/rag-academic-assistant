"""Per-visitor question limits (app/ratelimit.py)."""
from app import ratelimit
from app.ratelimit import QuestionLimiter


def test_limits_are_off_by_default():
    limiter = QuestionLimiter(0, 0)
    assert all(limiter.check("1.2.3.4") is None for _ in range(100))


def test_per_minute_and_per_day_limits():
    limiter = QuestionLimiter(per_minute=3, per_day=5)
    assert [limiter.check("a") for _ in range(3)] == [None, None, None]
    assert "wait a minute" in limiter.check("a")
    assert limiter.check("b") is None                 # other visitors are not affected
    # pretend the first three questions were asked two minutes ago
    limiter._times["a"] = type(limiter._times["a"])(t - 120 for t in limiter._times["a"])
    assert limiter.check("a") is None and limiter.check("a") is None   # 5 in 24 hours
    assert "limit of 5 questions" in limiter.check("a")


def test_chat_endpoint_returns_429(client, monkeypatch):
    monkeypatch.setattr(ratelimit, "limiter", QuestionLimiter(per_minute=1, per_day=0))
    assert client.post("/api/chat", json={"question": "hi"}).status_code == 200
    r = client.post("/api/chat", json={"question": "hi"})
    assert r.status_code == 429 and "wait a minute" in r.json()["detail"]
