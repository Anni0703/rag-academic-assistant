"""Staff accounts, sign-in sessions, roles and lockout (app/auth.py)."""
from app import auth, config


def sign_in(client, username, password):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def admin_token(client):
    return sign_in(client, "admin", "test-pass").json()["token"]


def test_passwords_are_hashed_and_salted():
    h1, h2 = auth.hash_password("correct horse"), auth.hash_password("correct horse")
    assert h1 != h2                                   # random salt
    assert h1.startswith("pbkdf2_sha256$") and "correct horse" not in h1
    assert auth.verify_password("correct horse", h1)
    assert not auth.verify_password("wrong horse", h1)
    assert not auth.verify_password("anything", "not-a-hash")


def test_initial_admin_signs_in_and_out(client):
    r = sign_in(client, "Admin", "test-pass")          # usernames are case-insensitive
    assert r.status_code == 200
    token = r.json()["token"]
    me = client.get("/api/auth/me", headers=bearer(token)).json()
    assert me["username"] == "admin" and me["role"] == "admin"
    assert "password_hash" not in me
    client.post("/api/auth/logout", headers=bearer(token))
    assert client.get("/api/auth/me", headers=bearer(token)).status_code == 401


def test_wrong_password_and_unknown_user(client):
    assert sign_in(client, "admin", "nope-nope").status_code == 401
    assert sign_in(client, "ghost", "whatever1").status_code == 401
    assert client.get("/api/admin/queries", headers=bearer("made-up-token")).status_code == 401


def test_new_staff_member_must_change_password_first(client):
    admin = bearer(admin_token(client))
    r = client.post("/api/admin/staff", headers=admin,
                    json={"username": "r.verma", "display_name": "Dr. R. Verma", "password": "Temp#2026", "role": "staff"})
    assert r.status_code == 201, r.text
    assert r.json()["must_change_password"] is True
    assert client.post("/api/admin/staff", headers=admin,
                       json={"username": "r.verma", "password": "Another#1"}).status_code == 409

    token = sign_in(client, "r.verma", "Temp#2026").json()["token"]
    staff = bearer(token)
    # blocked until the temporary password is changed
    assert client.get("/api/admin/queries", headers=staff).status_code == 403
    assert client.post("/api/auth/change-password", headers=staff,
                       json={"current_password": "wrong", "new_password": "Library#77"}).status_code == 400
    assert client.post("/api/auth/change-password", headers=staff,
                       json={"current_password": "Temp#2026", "new_password": "short"}).status_code == 400
    r = client.post("/api/auth/change-password", headers=staff,
                    json={"current_password": "Temp#2026", "new_password": "Library#77"})
    assert r.status_code == 200 and r.json()["must_change_password"] is False

    # staff can manage documents and see the dashboard, but not staff accounts
    assert client.get("/api/admin/queries", headers=staff).status_code == 200
    assert client.get("/api/admin/analytics", headers=staff).status_code == 200
    assert client.get("/api/admin/staff", headers=staff).status_code == 403
    r = client.post("/api/documents", headers=staff, files={"file": ("lib.txt", b"LIBRARY\nBooks are issued for 14 days.")},
                    data={"category": "Campus & Student Services", "title": "Library Rules"})
    assert r.status_code == 201
    assert r.json()["added_by"] == "Dr. R. Verma"


def test_deactivated_account_cannot_sign_in(client):
    admin = bearer(admin_token(client))
    user = client.post("/api/admin/staff", headers=admin,
                       json={"username": "temp.staff", "password": "Visitor#99"}).json()
    token = sign_in(client, "temp.staff", "Visitor#99").json()["token"]
    client.patch(f"/api/admin/staff/{user['id']}", headers=admin, json={"active": False})
    assert client.get("/api/auth/me", headers=bearer(token)).status_code == 401      # session ended
    assert sign_in(client, "temp.staff", "Visitor#99").status_code == 403
    assert client.delete(f"/api/admin/staff/{user['id']}", headers=admin).status_code == 200


def test_admin_safeguards(client):
    admin = bearer(admin_token(client))
    me = client.get("/api/auth/me", headers=admin).json()
    assert client.delete(f"/api/admin/staff/{me['id']}", headers=admin).status_code == 400
    assert client.patch(f"/api/admin/staff/{me['id']}", headers=admin, json={"role": "staff"}).status_code == 400
    assert client.post("/api/admin/staff", headers=admin,
                       json={"username": "x", "password": "Valid#123"}).status_code == 400      # username too short
    assert client.post("/api/admin/staff", headers=admin,
                       json={"username": "weak.pass", "password": "password"}).status_code == 400


def test_lockout_after_repeated_failures(client):
    admin = bearer(admin_token(client))
    client.post("/api/admin/staff", headers=admin, json={"username": "lock.test", "password": "Right#123"})
    for _ in range(config.LOGIN_MAX_ATTEMPTS):
        assert sign_in(client, "lock.test", "Wrong#123").status_code == 401
    r = sign_in(client, "lock.test", "Right#123")          # even the right password is refused now
    assert r.status_code == 429 and "Try again" in r.json()["detail"]
