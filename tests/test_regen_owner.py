"""SP-97: Status einer KI-Neuerzeugung enthält Personennamen -> nur für das Konto, das sie gestartet hat, und Admins.
Andere Bearbeiter erhalten 404 (keine Bestätigung, dass es den Auftrag gibt)."""
from __future__ import annotations

from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import auth

from .test_api import PW, anon, login  # noqa: F401 – Fixture


def _uid(name):
    con = auth.connect(api.AUTH_DB)
    return next(u["id"] for u in auth.list_users(con) if u["username"] == name)


def test_regen_status_only_owner_or_admin(anon, monkeypatch):  # noqa: F811
    con = auth.connect(api.AUTH_DB)
    auth.add_user(con, "bert", PW, "editor")
    job = {"job": "j1", "total": 1, "done": 1, "ok": 1, "running": False,
           "results": [{"id": "x", "person": "Erika Muster", "variant": "ai", "ok": True, "error": None}]}
    monkeypatch.setitem(api.REGEN_JOBS, "j1", job)
    monkeypatch.setitem(api.REGEN_OWNER, "j1", _uid("anna"))
    anna = login(anon, "anna")
    assert anna.get("/api/versions/regenerate/j1").json()["results"][0]["person"] == "Erika Muster"
    bert = login(TestClient(api.app), "bert")
    assert bert.get("/api/versions/regenerate/j1").status_code == 404
    admin = login(TestClient(api.app), "admin")
    assert admin.get("/api/versions/regenerate/j1").status_code == 200
