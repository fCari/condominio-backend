import pytest
from fastapi.testclient import TestClient

from app.adapters.auth import JWTAuth, User, hash_password
from app.api.app import create_app
from app.domain import Role
from app.services.chat import ChatService
from app.services.documents import DocumentService
from app.services.sync import SyncService

from .fakes import FakeKB, FakeStore

SECRET = "0123456789abcdef0123456789abcdef"


@pytest.fixture
def env():
    auth = JWTAuth(SECRET, 3600, {
        "resident": User(hash_password("res-pass"), Role.RESIDENT),
        "admin": User(hash_password("adm-pass"), Role.ADMIN)})
    kb, store = FakeKB(), FakeStore()
    app = create_app(auth=auth, chat=ChatService(kb), docs=DocumentService(store, kb, 5 << 20),
                     sync=SyncService(kb), max_upload=5 << 20, chat_timeout=1,
                     rate_rps=1000, rate_burst=1000)
    return TestClient(app), kb, store


def login(c, user, password):
    r = c.post("/api/auth/login", json={"username": user, "password": password})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}


def upload(c, headers, name, content):
    return c.post("/api/admin/documents", headers=headers, files={"file": (name, content)})


def test_health_login_and_auth(env):
    c, _, _ = env
    assert c.get("/health").status_code == 200
    assert c.post("/api/auth/login", json={"username": "admin", "password": "x"}).status_code == 401
    assert c.post("/api/auth/login", json={"usuario": "admin"}).status_code == 400
    for method, path in (("POST", "/api/chat"), ("GET", "/api/admin/documents"),
                         ("POST", "/api/admin/sync")):
        assert c.request(method, path).status_code == 401
    bad = {"Authorization": "Bearer token.basura.x"}
    assert c.get("/api/admin/documents", headers=bad).status_code == 401


def test_resident(env):
    c, kb, store = env
    h = login(c, "resident", "res-pass")
    assert upload(c, h, "x.txt", b"hola").status_code == 403
    for method, path in (("GET", "/api/admin/documents"), ("DELETE", "/api/admin/documents/x.txt"),
                         ("POST", "/api/admin/sync"), ("GET", "/api/admin/sync/status")):
        assert c.request(method, path, headers=h).status_code == 403
    assert not store.files and kb.starts == 0
    r = c.post("/api/chat", headers=h, json={"question": "¿Mudanza?", "sessionId": "s1"})
    assert r.json() == {"answer": "respuesta", "sources": [], "sessionId": "s1"}


def test_admin_flow(env):
    c, _, store = env
    h = login(c, "admin", "adm-pass")
    assert c.get("/api/admin/sync/status", headers=h).json() == {"job": None}
    assert upload(c, h, "../../mascotas v2.txt", b"3 mascotas").status_code == 201
    assert "mascotas-v2.txt" in store.files
    assert upload(c, h, "malo.exe", b"MZ").status_code == 415
    assert upload(c, h, "g.txt", b"a" * (7 << 20)).status_code == 400
    docs = c.get("/api/admin/documents", headers=h).json()["documents"]
    assert [d["status"] for d in docs] == ["PENDING"]
    assert c.post("/api/admin/sync", headers=h).status_code == 202
    assert c.post("/api/admin/sync", headers=h).status_code == 409
    assert c.delete("/api/admin/documents/mascotas-v2.txt", headers=h).status_code == 204
    assert c.delete("/api/admin/documents/no-existe.txt", headers=h).status_code == 404
    assert c.delete("/api/admin/documents/a%2Fb.txt", headers=h).status_code == 400


def test_login_rate_limit(env):
    c, _, _ = env
    codes = [c.post("/api/auth/login", json={}).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]


def test_spa(tmp_path):
    (tmp_path / "index.html").write_text("<p>spa</p>")
    (tmp_path / "main.abc.js").write_text("1")
    c = TestClient(create_app(auth=None, chat=None, docs=None, sync=None, max_upload=1,
                              chat_timeout=1, static_dir=str(tmp_path)))
    assert "immutable" in c.get("/main.abc.js").headers["cache-control"]
    assert c.get("/residentes/chat").text == "<p>spa</p>"
    assert c.get("/api/nada").json()["error"]["code"] == "not_found"
