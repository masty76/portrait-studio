"""SP-43a/b: Anbindungen – lokaler Ordner (echt), WebDAV/Webhook (httpx-Attrappe), SFTP/SMB (Test-Doubles).
Prüft Soll-Zustand je Person (übertragen, umbenennen, löschen), Gruppenfilter, Freigabe, Fehler/Backoff,
Signatur, Geheimnisse."""
from __future__ import annotations

import hashlib
import hmac
import io
import json

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from PIL import Image

import portrait_studio.api as api
from portrait_studio import auth, connectors, invites, targets

from .test_api import anon, login  # noqa: F401 – Fixtures


@pytest.fixture
def admin(anon, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(api.settings, "secret_key", Fernet.generate_key().decode())
    monkeypatch.setattr(api, "_kick_targets", lambda: None)  # deterministisch: Tests arbeiten die Queue selbst ab
    monkeypatch.setattr(api, "INVITE_DRAFTS", tmp_path / "inv")
    monkeypatch.setattr(invites, "BLOCKING", set())
    return login(TestClient(api.app), "admin")


def preset_id(c, name="Medikamenten-Etikett"):
    return next(p["id"] for p in c.get("/api/output-presets").json()["presets"] if p["name"] == name)


def run():
    return api._process_targets()


def local_target(c, path, **extra):
    r = c.post("/api/admin/targets", json={"name": "Dok-Ordner", "type": "local", "config": {"path": str(path)},
                                           "preset_id": preset_id(c), **extra})
    assert r.status_code == 200, r.text
    return r.json()


def person_photo(c, data, name="Erika Muster", ext="4711", group="bewohnende"):
    pid = c.post("/api/persons", json={"name": name, "external_id": ext, "group": group}).json()["id"]
    c.post("/api/process", files={"file": ("a.png", data)}, data={"person_id": pid})
    return pid


def test_local_sync_rename_exit(admin, astronaut_bytes, tmp_path):
    out = tmp_path / "dok"
    out.mkdir()
    t = local_target(admin, out)
    assert admin.post(f"/api/admin/targets/{t['id']}/test").json()["ok"]
    pid = person_photo(admin, astronaut_bytes)
    assert run() == {"ok": 1, "fehler": 0}
    f = out / "4711_Erika_Muster.jpg"
    assert f.exists() and Image.open(f).size == (300, 300)
    admin.patch(f"/api/persons/{pid}", json={"name": "Erika Neu"})              # Umbenennen
    run()
    assert sorted(p.name for p in out.iterdir()) == ["4711_Erika_Neu.jpg"]
    admin.post("/api/persons/exit", json={"ids": [pid]})                         # Austritt -> löschen
    run()
    assert list(out.iterdir()) == []
    st = admin.get("/api/admin/targets").json()
    assert st["targets"][0]["last_ok"] and st["queue"] == []


def test_group_filter_pending_and_manual_sync(admin, astronaut_bytes, tmp_path):
    out = tmp_path / "o"
    out.mkdir()
    t = local_target(admin, out, groups=["bewohnende"], auto=False)
    person_photo(admin, astronaut_bytes, "MA Person", "1", "mitarbeitende")
    b = person_photo(admin, astronaut_bytes, "Bew Person", "2", "bewohnende")
    run()
    assert list(out.iterdir()) == []                                             # auto aus
    assert admin.post(f"/api/admin/targets/{t['id']}/sync-all").json()["queued"] == 1
    run()
    assert [p.name for p in out.iterdir()] == ["2_Bew_Person.jpg"]
    # Einladungsfoto "zu prüfen" -> erst nach Freigabe übertragen
    admin.patch(f"/api/admin/targets/{t['id']}", json={"auto": True})
    link = admin.post("/api/persons/invite", json={"ids": [b], "channel": "link"}).json()["results"][0]["link"]
    g = TestClient(api.app, headers={"X-Invite-Token": link.split("#")[1]})
    g.post("/api/invite/photo", files={"file": ("a.png", astronaut_bytes, "image/png")})
    g.post("/api/invite/confirm", json={"consent": True})
    pend = admin.get("/api/portraits?status=pending").json()["portraits"][0]
    before = (out / "2_Bew_Person.jpg").stat().st_mtime_ns
    run()
    assert (out / "2_Bew_Person.jpg").stat().st_mtime_ns == before
    admin.post(f"/api/portraits/{pend['id']}/approve")
    run()
    con = auth.connect(api.AUTH_DB)
    assert con.execute("SELECT portrait_id FROM export_files").fetchone()[0] == pend["id"]


def test_failure_backoff_and_retry(admin, astronaut_bytes, tmp_path):
    out = tmp_path / "weg"
    out.mkdir()
    t = local_target(admin, out)
    out.rmdir()                                                                  # Ziel verschwindet
    person_photo(admin, astronaut_bytes)
    assert run() == {"ok": 0, "fehler": 1}
    st = admin.get("/api/admin/targets").json()
    assert st["queue"][0]["pending"] == 1 and st["targets"][0]["last_error"]
    assert run() == {"ok": 0, "fehler": 0}                                       # Backoff: noch nicht fällig
    out.mkdir()
    admin.post(f"/api/admin/targets/{t['id']}/retry")
    assert run()["ok"] == 1 and len(list(out.iterdir())) == 1


def test_validation_and_secret(admin, tmp_path):
    bad = [{"name": "x", "type": "ftp"}, {"name": "x", "type": "local", "config": {"path": "relativ"}},
           {"name": "x", "type": "smb", "config": {"host": "srv"}, "preset_id": preset_id(admin)},
           {"name": "x", "type": "webdav", "config": {"url": "ftp://x"}, "preset_id": preset_id(admin)},
           {"name": "x", "type": "local", "config": {"path": "/tmp"}}]
    for b in bad:
        assert admin.post("/api/admin/targets", json=b).status_code == 400, b
    r = admin.post("/api/admin/targets", json={"name": "Share", "type": "smb", "preset_id": preset_id(admin),
                                               "config": {"host": "srv", "share": "Dok", "username": "svc"},
                                               "secret": "smb-geheim-77"}).json()
    assert r["secret_set"] and "secret" not in r
    assert b"smb-geheim-77" not in api.AUTH_DB.read_bytes()
    assert login(TestClient(api.app)).get("/api/admin/targets").status_code == 403


def test_webhook_signed_events(admin, astronaut_bytes, monkeypatch):
    import httpx
    calls = []
    monkeypatch.setattr(httpx, "post", lambda url, content, headers, timeout: calls.append((url, content, headers))
                        or httpx.Response(200))
    admin.post("/api/admin/targets", json={"name": "Hook", "type": "webhook", "secret": "hook-secret",
                                           "config": {"url": "https://dok.example.org/hook",
                                                      "events": ["portrait.approved", "person.exited"]}})
    pid = person_photo(admin, astronaut_bytes)
    admin.post("/api/persons/exit", json={"ids": [pid]})
    run()
    events = [h["X-Portrait-Event"] for _, _, h in calls]
    assert events == ["portrait.approved", "person.exited"]
    url, body, headers = calls[0]
    assert headers["X-Portrait-Signature"] == "sha256=" + hmac.new(b"hook-secret", body, hashlib.sha256).hexdigest()
    data = json.loads(body)
    assert data["person"]["name"] == "Erika Muster" and data["person"]["external_id"] == "4711"


def test_webdav_put_delete(admin, astronaut_bytes, monkeypatch):
    import httpx
    seen = []

    def handler(req):
        seen.append((req.method, req.url.path, len(req.content or b"")))
        return httpx.Response(201 if req.method == "PUT" else 204)
    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    admin.post("/api/admin/targets", json={"name": "DAV", "type": "webdav", "preset_id": preset_id(admin),
                                           "config": {"url": "https://dav.example.org/portraits"}})
    pid = person_photo(admin, astronaut_bytes)
    run()
    admin.delete(f"/api/persons/{pid}")
    run()
    assert seen[0][:2] == ("PUT", "/portraits/4711_Erika_Muster.jpg") and seen[0][2] > 1000
    assert seen[1][:2] == ("DELETE", "/portraits/4711_Erika_Muster.jpg")


class FakeSFTP:
    files: dict = {}

    def putfo(self, fo, path): self.files[path] = fo.read()
    def posix_rename(self, a, b): self.files[b] = self.files.pop(a)
    def remove(self, p): self.files.pop(p)
    def stat(self, p): return True


class FakeTransport:
    key = b"server-key-1"

    def __init__(self, addr): self.addr = addr
    def start_client(self, timeout=None): pass
    def get_remote_server_key(self): return type("K", (), {"asbytes": lambda s: FakeTransport.key})()
    def auth_password(self, u, p): assert p == "sftp-pw"
    def close(self): pass


def test_sftp_tofu_hostkey(admin, astronaut_bytes, monkeypatch):
    import paramiko
    monkeypatch.setattr(paramiko, "Transport", FakeTransport)
    monkeypatch.setattr(paramiko.SFTPClient, "from_transport", staticmethod(lambda t: FakeSFTP()))
    FakeSFTP.files = {}
    t = admin.post("/api/admin/targets", json={"name": "SFTP", "type": "sftp", "preset_id": preset_id(admin),
                                               "secret": "sftp-pw", "config": {"host": "sftp.example.org",
                                                                                "path": "/in", "username": "u"}}).json()
    person_photo(admin, astronaut_bytes)
    assert run()["fehler"] == 1                                                   # Schlüssel unbekannt -> erst testen
    assert "SHA256:" in admin.post(f"/api/admin/targets/{t['id']}/test").json()["message"]
    admin.post(f"/api/admin/targets/{t['id']}/retry")
    assert run()["ok"] == 1 and "/in/4711_Erika_Muster.jpg" in FakeSFTP.files
    FakeTransport.key = b"anderer-server"                                         # Schlüssel geändert -> Abbruch
    with pytest.raises(connectors.ConnectorError, match="geändert"):
        targets.connector(targets.get(auth.connect(api.AUTH_DB), t["id"]), api.settings.secret_key).put("x.jpg", b"1")


def test_smb_put_delete(admin, astronaut_bytes, monkeypatch):
    import smbclient
    files = {}

    class F(io.BytesIO):
        def __init__(self, path): super().__init__(); self.path = path
        def __exit__(self, *a): files[self.path] = self.getvalue()
    monkeypatch.setattr(smbclient, "register_session", lambda host, **kw: None)
    monkeypatch.setattr(smbclient, "open_file", lambda path, mode: F(path))
    monkeypatch.setattr(smbclient, "remove", lambda path: files.pop(path))
    admin.post("/api/admin/targets", json={"name": "SMB", "type": "smb", "preset_id": preset_id(admin),
                                           "secret": "pw", "config": {"host": "fs01", "share": "Dok", "path": "Portraits"}})
    pid = person_photo(admin, astronaut_bytes)
    run()
    assert list(files) == ["\\\\fs01\\Dok\\Portraits\\4711_Erika_Muster.jpg"]
    admin.post("/api/persons/exit", json={"ids": [pid], "immediate": True})
    run()
    assert files == {}


def test_bad_filename_rejected():
    with pytest.raises(connectors.ConnectorError):
        connectors._safe("../etc/passwd")


def test_avatar_in_all_output_channels(admin, astronaut_bytes, tmp_path):
    """SP-74: Person ohne Foto mit gewähltem Avatar -> Anbindung bekommt den Avatar („_avatar“ im Namen), öffentliche
    URL/API liefern ihn mit Header X-Avatar, Druckbogen druckt ihn; ein freigegebenes Foto ersetzt ihn überall."""
    out = tmp_path / "dok"
    out.mkdir()
    local_target(admin, out)
    pid = admin.post("/api/persons", json={"name": "Vera Avatar", "external_id": "4712", "group": "bewohnende"}).json()["id"]
    run()
    assert list(out.iterdir()) == []                                              # weder Foto noch Avatar
    assert admin.post(f"/api/persons/{pid}/declined", json={"declined": True, "avatar": "n"}).status_code == 200
    run()
    assert [p.name for p in out.iterdir()] == ["4712_Vera_Avatar_avatar.jpg"]
    assert Image.open(out / "4712_Vera_Avatar_avatar.jpg").size == (300, 300)    # Profilgröße wie ein Portrait

    web = next(p for p in admin.get("/api/output-presets").json()["presets"] if p["name"] == "Website")
    url = admin.post("/api/admin/public-links", json={"person_id": pid, "preset_id": web["id"]}).json()["url"]
    img = TestClient(api.app).get("/" + url.split("/", 3)[3])
    assert img.status_code == 200 and img.headers["x-avatar"] == "n"
    lay = admin.get("/api/print-layouts").json()["layouts"][0]["id"]
    r = admin.post("/api/print", json={"layout_id": lay, "person_ids": [pid]})
    assert r.status_code == 200 and r.headers["x-printed-count"] == "1"

    # Foto kommt -> ersetzt den Avatar (Verzicht wird mit der Abgabe aufgehoben; hier Studio-Aufnahme)
    admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)}, data={"person_id": pid})
    run()
    assert [p.name for p in out.iterdir()] == ["4712_Vera_Avatar.jpg"]
    assert "x-avatar" not in TestClient(api.app).get("/" + url.split("/", 3)[3]).headers
