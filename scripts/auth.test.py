from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server.auth as auth
import server.db as db
from server.app import app


class MemoryUsers:
    def __init__(self):
        self.rows = []

    def find_user(self, username):
        for row in self.rows:
            if row["username"] == username:
                return dict(row)
        return None

    def insert_user(self, username, password_hash):
        if self.find_user(username):
            return False
        self.rows.append({"username": username, "password_hash": password_hash})
        return True


def use_memory_users(monkeypatch):
    store = MemoryUsers()
    monkeypatch.setattr(db, "find_user", store.find_user)
    monkeypatch.setattr(db, "insert_user", store.insert_user)
    monkeypatch.setattr(db, "init_schema", lambda: None)
    auth._sessions.clear()
    return store


def test_login_uses_database_users_not_a_fixed_account(monkeypatch):
    store = use_memory_users(monkeypatch)
    store.insert_user("melo", auth.hash_password("court-pass"))

    assert auth.credentials_match("admin", "admin123") is False
    assert auth.credentials_match("melo", "wrong") is False
    assert auth.credentials_match("melo", "court-pass") is True

    client = app.test_client()
    ok = client.post("/api/auth/login", json={"username": "melo", "password": "court-pass"})
    assert ok.status_code == 200
    assert ok.json["user"] == "melo"
    assert client.get("/api/auth/me").json["user"] == "melo"


def test_logged_in_user_can_add_another_account(monkeypatch):
    store = use_memory_users(monkeypatch)
    store.insert_user("melo", auth.hash_password("court-pass"))
    client = app.test_client()

    blocked = client.post(
        "/api/auth/users",
        json={"username": "ray", "password": "share-me"},
    )
    assert blocked.status_code == 401

    client.post("/api/auth/login", json={"username": "melo", "password": "court-pass"})
    created = client.post(
        "/api/auth/users",
        json={"username": "ray", "password": "share-me"},
    )
    assert created.status_code == 201
    assert created.json["user"] == "ray"

    duplicate = client.post(
        "/api/auth/users",
        json={"username": "ray", "password": "another"},
    )
    assert duplicate.status_code == 409

    client.post("/api/auth/logout")
    ray = app.test_client()
    logged_in = ray.post("/api/auth/login", json={"username": "ray", "password": "share-me"})
    assert logged_in.status_code == 200
    assert logged_in.json["user"] == "ray"


def test_login_gates_pages_and_data(monkeypatch):
    store = use_memory_users(monkeypatch)
    store.insert_user("admin", auth.hash_password("admin123"))
    client = app.test_client()

    home = client.get("/")
    assert home.status_code == 302
    assert home.headers["Location"].startswith("/login")

    player = client.get("/player?name=Melo")
    assert player.status_code == 302
    assert "/login" in player.headers["Location"]
    assert "redirect=" in player.headers["Location"]

    denied = client.get("/api/matches")
    assert denied.status_code == 401

    bad = client.post("/api/auth/login", json={"username": "admin", "password": "nope"})
    assert bad.status_code == 401

    ok = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert ok.status_code == 200
    assert ok.json["user"] == "admin"

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json["user"] == "admin"

    again = client.get("/")
    assert again.status_code != 302

    client.post("/api/auth/logout")
    public_asset = client.get("/favicon.svg")
    assert public_asset.status_code != 302
    assert client.get("/api/matches").status_code == 401


def test_session_expires(monkeypatch):
    use_memory_users(monkeypatch)
    token = auth.issue_session("admin")
    assert auth.session_user(token) == "admin"
    auth.drop_session(token)
    assert auth.session_user(token) is None
