"""SP-23: Profil, Benutzerverwaltung (Admin) und Galerie.

Nutzt die Fixtures aus test_api.py (eigene DB/Jobs-Ordner, Freistellungs-Attrappe, Benutzer anna + admin).
"""
from __future__ import annotations

import io
import zipfile

import pytest
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import auth

from .conftest import dir_person
from .test_api import PW, anon, client, login, restrict  # noqa: F401 – Fixtures


@pytest.fixture
def admin(anon):  # noqa: F811
    return login(TestClient(api.app), "admin")


def upload(c: TestClient, data: bytes, person="Erika Muster", group="mitarbeitende", **extra):
    r = c.post("/api/process", files={"file": ("a.png", data, "image/png")},
               data={"background": "white", "person": person, "group": group, **extra})
    assert r.status_code == 200, r.text
    return r.json()


# --- Profil ---------------------------------------------------------------------------------------
def test_profile_update(client):  # noqa: F811
    r = client.patch("/api/me", json={"display_name": "  Anna   Muster ", "email": "anna@example.org"})
    assert r.status_code == 200 and r.json()["display_name"] == "Anna Muster"
    assert client.get("/api/me").json()["email"] == "anna@example.org"
    assert client.patch("/api/me", json={"email": "kein-mail"}).status_code == 400


def test_change_password_keeps_own_session_ends_others(anon):  # noqa: F811
    a1, a2 = login(TestClient(api.app)), login(TestClient(api.app))
    assert a1.post("/api/me/password", json={"old": "falsch-falsch", "new": "x" * 12}).status_code == 400
    assert a1.post("/api/me/password", json={"old": PW, "new": "kurz"}).status_code == 400
    assert a1.post("/api/me/password", json={"old": PW, "new": "neues-passwort-1"}).status_code == 200
    assert a1.get("/api/me").status_code == 200      # eigene Session bleibt
    assert a2.get("/api/me").status_code == 401      # andere Geräte abgemeldet
    assert TestClient(api.app).post("/api/login", json={"username": "anna", "password": "neues-passwort-1"}).status_code == 200


def test_logout_all(anon):  # noqa: F811
    a1, a2 = login(TestClient(api.app)), login(TestClient(api.app))
    assert a1.post("/api/me/logout-all").status_code == 200
    assert a1.get("/api/me").status_code == 401 and a2.get("/api/me").status_code == 401


def test_last_login_recorded(client):  # noqa: F811
    assert client.get("/api/me").json()["last_login"]


# --- Benutzerverwaltung ---------------------------------------------------------------------------
def test_admin_endpoints_forbidden_for_users(client):  # noqa: F811
    assert client.get("/api/admin/users").status_code == 403
    assert client.post("/api/admin/users", json={"username": "x"}).status_code == 403


def test_admin_create_user_with_generated_password(admin):
    r = admin.post("/api/admin/users", json={"username": "bert", "display_name": "Bert", "email": "b@example.org"})
    assert r.status_code == 200, r.text
    pw = r.json()["password"]
    assert TestClient(api.app).post("/api/login", json={"username": "bert", "password": pw}).status_code == 200
    names = [u["username"] for u in admin.get("/api/admin/users").json()["users"]]
    assert "bert" in names
    assert all("pw_hash" not in u for u in admin.get("/api/admin/users").json()["users"])
    assert admin.post("/api/admin/users", json={"username": "BERT"}).status_code == 409  # Groß/klein egal
    assert admin.post("/api/admin/users", json={"username": "x y"}).status_code == 400
    assert admin.post("/api/admin/users", json={"username": "neu", "email": "kaputt"}).status_code == 400
    assert "neu" not in [u["username"] for u in admin.get("/api/admin/users").json()["users"]]


def _uid(admin: TestClient, name: str) -> int:
    return next(u["id"] for u in admin.get("/api/admin/users").json()["users"] if u["username"] == name)


def test_admin_disable_role_reset_delete(admin):
    anna = login(TestClient(api.app))
    uid = _uid(admin, "anna")
    assert admin.patch(f"/api/admin/users/{uid}", json={"active": False}).status_code == 200
    assert anna.get("/api/me").status_code == 401  # Sperre beendet Sessions sofort
    assert admin.patch(f"/api/admin/users/{uid}", json={"active": True, "role": "admin"}).json()["role"] == "admin"
    pw = admin.post(f"/api/admin/users/{uid}/password").json()["password"]
    assert TestClient(api.app).post("/api/login", json={"username": "anna", "password": pw}).status_code == 200
    assert admin.delete(f"/api/admin/users/{uid}").status_code == 200
    assert admin.delete(f"/api/admin/users/{uid}").status_code == 404


def test_admin_cannot_lock_out_self_or_last_admin(admin, anon):  # noqa: F811
    me = admin.get("/api/me").json()["id"]
    assert admin.patch(f"/api/admin/users/{me}", json={"active": False}).status_code == 400
    assert admin.patch(f"/api/admin/users/{me}", json={"role": "user"}).status_code == 400
    assert admin.delete(f"/api/admin/users/{me}").status_code == 400
    # auch über die Bibliothek: letzter aktiver Admin bleibt
    con = auth.connect(api.AUTH_DB)
    with pytest.raises(ValueError):
        auth.admin_update(con, me, role="user")


def test_existing_db_is_migrated(tmp_path):
    """Datenbank von SP-16 (ohne display_name/email/last_login) wird beim Öffnen erweitert."""
    import sqlite3
    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.executescript("CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE, "
                      "pw_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'user', active INTEGER NOT NULL DEFAULT 1, "
                      "created REAL NOT NULL); INSERT INTO users VALUES (1, 'alt', 'x', 'admin', 1, 0);")
    con.close()
    assert auth.list_users(auth.connect(db))[0]["display_name"] == ""


# --- Galerie --------------------------------------------------------------------------------------
def test_gallery_lists_own_admin_sees_all(client, admin, astronaut_bytes):  # noqa: F811
    restrict()  # SP-42: eingeschränktes Konto -> nur eigene Uploads
    upload(client, astronaut_bytes, person="Erika Muster")
    upload(admin, astronaut_bytes, person="Hans Admin", group="bewohnende")
    mine = client.get("/api/portraits").json()["portraits"]
    assert [p["person"] for p in mine] == ["Erika Muster"]
    assert mine[0]["group"] == "mitarbeitende" and mine[0]["source"] == "studio"
    assert client.get(mine[0]["urls"]["preview"]).status_code == 200
    every = admin.get("/api/portraits").json()["portraits"]
    assert {p["person"] for p in every} == {"Erika Muster", "Hans Admin"}
    assert [p["person"] for p in admin.get("/api/portraits?mine=true").json()["portraits"]] == ["Hans Admin"]
    assert [p["person"] for p in admin.get("/api/portraits?group=bewohnende").json()["portraits"]] == ["Hans Admin"]
    assert [p["person"] for p in admin.get("/api/portraits?q=erika").json()["portraits"]] == ["Erika Muster"]
    assert admin.get("/api/portraits?q=%25").json()["portraits"] == []  # % ist kein Platzhalter


def test_gallery_edit_delete_and_foreign_access(client, admin, astronaut_bytes):  # noqa: F811
    restrict()  # SP-42: eingeschränktes Konto -> nur eigene Uploads
    pid = upload(admin, astronaut_bytes, person="Hans")["id"]
    assert client.patch(f"/api/portraits/{pid}", json={"person": "X"}).status_code == 404  # fremd
    assert client.delete(f"/api/portraits/{pid}").status_code == 404
    r = admin.patch(f"/api/portraits/{pid}", json={"person": "Hans Muster", "group": "bewohnende"})
    assert r.status_code == 200 and r.json()["person"] == "Hans Muster"
    assert admin.patch(f"/api/portraits/{pid}", json={"group": "gäste"}).status_code == 400
    assert admin.delete(f"/api/portraits/{pid}").status_code == 200
    assert not (api.JOBS / pid).exists()
    assert admin.get("/api/portraits").json()["portraits"] == []


def export(c: TestClient, **form):
    return c.post("/api/export", data=form)


def test_export_selected_zip_and_single(client, astronaut_bytes):  # noqa: F811
    a = upload(client, astronaut_bytes, person="Erika Muster")["id"]
    b = upload(client, astronaut_bytes, person="Erika Muster")["id"]
    r = export(client, scope="selected", ids=f"{a},{b}", type="png", fmt="1:1")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert len(names) == 2 and names[0] == "Erika_Muster_1x1.png" and names[1].startswith("Erika_Muster_1x1_")
    r = export(client, scope="selected", ids=a)  # einzeln -> direkt die Datei
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert 'filename="Erika_Muster.jpg"' in r.headers["content-disposition"]
    assert export(client, scope="selected", ids="").status_code == 404
    assert export(client, scope="selected", ids=a, type="exe").status_code == 400
    assert export(client, scope="selected", ids=a, fmt="16:9").status_code == 400
    assert export(client, scope="bogus").status_code == 400


def test_export_new_then_all(client, astronaut_bytes):  # noqa: F811
    a = upload(client, astronaut_bytes, person="A")["id"]
    upload(client, astronaut_bytes, person="B")
    assert len(client.get("/api/portraits?new=true").json()["portraits"]) == 2
    export(client, scope="selected", ids=a)                       # einzeln exportiert -> nicht mehr neu
    r = export(client, scope="new")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"  # nur noch B übrig
    assert export(client, scope="new").status_code == 404        # nichts Neues mehr
    upload(client, astronaut_bytes, person="C")
    r = export(client, scope="all")
    assert len(zipfile.ZipFile(io.BytesIO(r.content)).namelist()) == 3
    assert client.get("/api/portraits?new=true").json()["portraits"] == []


def test_export_respects_visibility(client, admin, astronaut_bytes):  # noqa: F811
    restrict()  # SP-42: eingeschränktes Konto -> nur eigene Uploads
    pid = upload(admin, astronaut_bytes)["id"]
    upload(client, astronaut_bytes)
    assert export(client, scope="selected", ids=pid).status_code == 404
    r = export(client, scope="all")
    assert r.headers["content-type"] == "image/jpeg"  # nur das eigene
    r = export(admin, scope="all")
    assert len(zipfile.ZipFile(io.BytesIO(r.content)).namelist()) == 2


def test_only_template_stored(client, astronaut_bytes):  # noqa: F811
    pid = upload(client, astronaut_bytes)["id"]
    assert sorted(p.name for p in (api.JOBS / pid).iterdir()) == ["cutout.png", "meta.json"]


def _img(c: TestClient, url: str):
    import cv2
    import numpy as np
    r = c.get(url)
    assert r.status_code == 200, r.text
    return cv2.imdecode(np.frombuffer(r.content, np.uint8), cv2.IMREAD_UNCHANGED)


def test_render_formats_backgrounds_types(client, astronaut_bytes):  # noqa: F811
    pid = upload(client, astronaut_bytes)["id"]
    base = f"/api/portraits/{pid}/image"
    assert _img(client, base).shape == (1280, 1024, 3)
    assert _img(client, base + "?fmt=1:1").shape == (1024, 1024, 3)
    assert _img(client, base + "?fmt=2:3").shape == (1280, 853, 3)
    assert _img(client, base + "?type=cutout").shape[2] == 4
    assert _img(client, base + "?type=png&bg=transparent").shape[2] == 4
    white = _img(client, base + "?bg=white")
    navy = _img(client, base + "?bg=navy")
    assert white[5, 5].mean() > 240 and navy[5, 5].mean() < 80  # Ecke = Hintergrund
    assert _img(client, base + "?w=200").shape[1] == 200      # Vorschau verkleinert + gecacht
    assert any((api.CACHE / pid).iterdir())
    assert client.get(base + "?bg=gibtsnicht").status_code == 400
    r = client.get(base + "?dl=true&fmt=2:3")
    assert 'filename="Erika_Muster_2x3.jpg"' in r.headers["content-disposition"]


def test_default_background_applies_to_all(client, admin, astronaut_bytes):  # noqa: F811
    pid = upload(client, astronaut_bytes)["id"]
    assert client.put("/api/admin/default-background", json={"key": "navy"}).status_code == 403
    assert admin.put("/api/admin/default-background", json={"key": "navy"}).status_code == 200
    assert client.get("/api/presets").json()["default"] == "navy"
    assert _img(client, f"/api/portraits/{pid}/image")[5, 5].mean() < 80
    assert admin.put("/api/admin/default-background", json={"key": "nope"}).status_code == 400


def test_background_upload_replace_delete(client, admin, astronaut_bytes):  # noqa: F811
    import cv2
    import numpy as np
    red = cv2.imencode(".png", np.full((600, 500, 3), (0, 0, 255), np.uint8))[1].tobytes()  # BGR rot
    green = cv2.imencode(".png", np.full((600, 500, 3), (0, 255, 0), np.uint8))[1].tobytes()
    up = lambda c, data, **f: c.post("/api/admin/backgrounds", files={"file": ("bg.png", data, "image/png")},  # noqa: E731
                                     data={"name": "Wand Rot", **f})
    assert up(client, red).status_code == 403
    r = up(admin, red)
    assert r.status_code == 200 and r.json()["key"] == "img:Wand Rot"
    assert up(admin, red).status_code == 409
    assert "img:Wand Rot" in client.get("/api/presets").json()["presets"]
    pid = upload(client, astronaut_bytes)["id"]
    url = f"/api/portraits/{pid}/image?bg=img:Wand Rot"
    px = _img(client, url)[5, 5]
    assert px[2] > 200 and px[1] < 50                          # rot (BGR)
    assert _img(client, url + "&w=120")[5, 5][2] > 200          # Vorschau gecacht ...
    import os
    import time
    time.sleep(1.1)
    assert up(admin, green, replace="true").status_code == 200  # ... und nach Ersetzen neu
    f = api.BACKGROUNDS / "Wand Rot.jpg"
    os.utime(f, (time.time() + 5, time.time() + 5))
    assert _img(client, url + "&w=120")[5, 5][1] > 200
    admin.put("/api/admin/default-background", json={"key": "img:Wand Rot"})
    assert admin.delete("/api/admin/backgrounds/img:Wand Rot").json()["default"] == "studio-grey"
    assert admin.delete("/api/admin/backgrounds/white").status_code == 400  # eingebaute bleiben
    small = cv2.imencode(".png", np.zeros((100, 100, 3), np.uint8))[1].tobytes()
    assert up(admin, small).status_code == 422
    assert up(admin, b"kein bild").status_code == 422
    assert admin.post("/api/admin/backgrounds", files={"file": ("x.png", red)}, data={"name": "../.."}).status_code == 400


def test_background_preview(client):  # noqa: F811
    r = client.get("/api/backgrounds/preview?key=transparent")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert client.get("/api/backgrounds/preview?key=nope").status_code == 404


def test_ai_enhanced_keeps_fixed_image(client, astronaut_bytes, monkeypatch):  # noqa: F811
    """KI-Bild lässt sich nicht neu zusammensetzen -> enhanced.jpg wird gespeichert und für jpg/png genutzt."""
    from portrait_studio.pipeline import enhance_openai
    monkeypatch.setattr(enhance_openai, "available", lambda cfg: True)
    monkeypatch.setattr(enhance_openai, "enhance", lambda rgb, key, model, *a, **kw: rgb * 0)  # schwarz = "veredelt"
    j = upload(client, astronaut_bytes, enhance="true")
    assert j["ai_enhanced"] and (api.JOBS / j["id"] / "enhanced.jpg").exists()
    assert _img(client, f"/api/portraits/{j['id']}/image?bg=white").max() < 20   # KI-Bild, nicht weiß
    assert _img(client, f"/api/portraits/{j['id']}/image?type=cutout").shape[2] == 4


def test_migrate_old_job_files(tmp_path):
    import json

    from portrait_studio import portraits
    jobs = tmp_path / "jobs"
    for name, ai in (("a", False), ("b", True), ("c", False)):
        d = jobs / name
        d.mkdir(parents=True)
        (d / "meta.json").write_text(json.dumps({"ai_enhanced": ai}))
        (d / "portrait.jpg").write_bytes(b"x")
        (d / "portrait.png").write_bytes(b"x")
        if name != "c":                       # c ohne Vorlage -> nicht anfassen
            (d / "cutout.png").write_bytes(b"x")
    assert portraits.migrate_files(jobs) == 2
    assert sorted(p.name for p in (jobs / "a").iterdir()) == ["cutout.png", "meta.json"]
    assert sorted(p.name for p in (jobs / "b").iterdir()) == ["cutout.png", "enhanced.jpg", "meta.json"]
    assert (jobs / "c" / "portrait.jpg").exists()
    assert portraits.migrate_files(jobs) == 0


def test_openai_prompt_per_group(client, admin, astronaut_bytes, monkeypatch):  # noqa: F811
    """Q9: Bewohnende dürfen veredelt werden; Prompt je Gruppe aus den Einstellungen."""
    calls, real = [], api.process

    def spy(data, cfg, bg, enhance, enhance_prompt=None, enhance_if=None):
        calls.append((enhance, enhance_prompt))
        return real(data, cfg, bg, False)
    monkeypatch.setattr(api, "process", spy)
    admin.put("/api/admin/settings", json={"prompt_bewohnende": "Prompt B {kein link nötig}"})
    upload(client, astronaut_bytes, group="bewohnende", enhance="true")
    upload(client, astronaut_bytes, group="mitarbeitende", enhance="true")
    assert calls[0] == (True, "Prompt B {kein link nötig}")
    assert calls[1][0] is True and "studio headshot" in calls[1][1]


def test_no_automatic_deletion_by_default(client, astronaut_bytes):  # noqa: F811
    """Q10: Portraits bleiben bis zum Austritt – auch sehr alte werden nicht automatisch gelöscht."""
    import os
    pid = upload(client, astronaut_bytes)["id"]
    os.utime(api.JOBS / pid, (1_000_000, 1_000_000))
    upload(client, astronaut_bytes)  # löst Aufräumen aus
    assert pid in [p["id"] for p in client.get("/api/portraits").json()["portraits"]]


def test_person_delete_removes_all_portraits_keeps_invites(client, admin, astronaut_bytes):  # noqa: F811
    restrict()  # SP-42: eingeschränktes Konto -> nur eigene Uploads
    a = upload(client, astronaut_bytes, person="Erika Muster")["id"]
    b = upload(client, astronaut_bytes, person="  erika   muster ")["id"]
    keep = upload(client, astronaut_bytes, person="Hans Muster")["id"]
    other = upload(admin, astronaut_bytes, person="Erika Muster")["id"]   # fremdes Bild
    dir_person("Erika Muster", unit="Testbereich")  # SP-62: eingeladen wird aus dem Verzeichnis (eigener Bereich)
    client.post("/api/invites", json={"person": "Erika Muster"})
    r = client.post("/api/portraits/person-delete", json={"person": "Erika Muster"})
    assert r.status_code == 200 and r.json() == {"deleted": 2}
    # Q28: nur Bilder – der offene Einladungslink der Person bleibt gültig
    assert any(i["person"] == "Erika Muster" and i["state"] == "open" for i in client.get("/api/invites").json()["invites"])
    assert not (api.JOBS / a).exists() and not (api.JOBS / b).exists() and (api.JOBS / keep).exists()
    assert (api.JOBS / other).exists()  # Benutzer:innen löschen nur eigene
    assert admin.post("/api/portraits/exit", json={"person": "erika muster"}).json()["deleted"] == 1
    assert client.post("/api/portraits/person-delete", json={"person": "Niemand"}).status_code == 404
    assert client.post("/api/portraits/exit", json={"person": "Hans Muster"}).json()["deleted"] == 1  # alter Pfad


def test_retention_removes_from_gallery(client, astronaut_bytes, monkeypatch):  # noqa: F811
    import os
    monkeypatch.setattr(api.settings, "portrait_retention_days", 90)  # optional per .env einstellbar
    pid = upload(client, astronaut_bytes)["id"]
    old = 1_000_000
    os.utime(api.JOBS / pid, (old, old))
    upload(client, astronaut_bytes)  # löst Aufräumen aus
    ids = [p["id"] for p in client.get("/api/portraits").json()["portraits"]]
    assert pid not in ids and len(ids) == 1


def test_pages_require_login(anon):  # noqa: F811
    for page in ("/", "/gallery.html", "/invites.html", "/profile.html", "/admin.html", "/settings.html", "/persons.html",
                 "/dashboard.html", "/audit.html"):
        r = anon.get(page, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/login.html", page
    assert anon.get("/app.js").status_code == 200 and anon.get("/e").status_code == 200


def test_invite_lands_in_gallery(client, astronaut_bytes, monkeypatch, tmp_path):  # noqa: F811
    from portrait_studio import invites
    monkeypatch.setattr(invites, "BLOCKING", set())
    monkeypatch.setattr(api, "INVITE_DRAFTS", tmp_path / "invites")
    # SP-56: einladendes Konto braucht den Bereich der Person
    con = auth.connect(api.AUTH_DB)
    anna = con.execute("SELECT id FROM users WHERE username = 'anna'").fetchone()[0]
    auth.admin_update(con, anna, units=["Haus A"])
    dir_person("Eva Einladung", unit="Haus A")
    link = client.post("/api/invites", json={"person": "Eva Einladung"}).json()["link"]
    g = TestClient(api.app, headers={"X-Invite-Token": link.split("#")[1]})
    g.post("/api/invite/photo", files={"file": ("a.png", astronaut_bytes, "image/png")})
    assert g.post("/api/invite/confirm", json={"consent": True}).status_code == 200
    p = client.get("/api/portraits?source=invite").json()["portraits"]
    assert [x["person"] for x in p] == ["Eva Einladung"]


def test_reused_user_id_does_not_inherit_images(admin, astronaut_bytes):
    """SQLite vergibt IDs gelöschter Konten neu – das neue Konto darf die alten Bilder nicht sehen."""
    pw = admin.post("/api/admin/users", json={"username": "alt"}).json()["password"]
    alt = TestClient(api.app)
    assert alt.post("/api/login", json={"username": "alt", "password": pw}).status_code == 200
    job = upload(alt, astronaut_bytes)
    old_id = _uid(admin, "alt")
    admin.delete(f"/api/admin/users/{old_id}")
    pw2 = admin.post("/api/admin/users", json={"username": "neu", "units": ["Pflege"]}).json()["password"]
    assert _uid(admin, "neu") == old_id  # ID tatsächlich wiederverwendet
    neu = TestClient(api.app)
    neu.post("/api/login", json={"username": "neu", "password": pw2})
    assert neu.get(job["urls"]["preview"]).status_code == 404
    assert neu.get("/api/portraits").json()["portraits"] == []
    assert admin.get(job["urls"]["preview"]).status_code == 200  # Admin sieht es weiterhin
