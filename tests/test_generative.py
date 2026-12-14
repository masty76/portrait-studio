"""SP-29: Generative Zusatzoption „Kleidung vereinheitlichen“ – nur ausdrücklich pro Foto, nur mit KI-Veredelung,
Prompt aus den Einstellungen, gekennzeichnet (ai_options). Nie bei Einladungen."""
from __future__ import annotations

from fastapi.testclient import TestClient

import portrait_studio.api as api

from .test_api import anon, client, login  # noqa: F401 – Fixtures
from .test_invites import ai_on, guest, inv_env, make_invite, no_blocking, upload  # noqa: F401


def test_clothing_only_on_request(inv_env, astronaut_bytes, ai_on):  # noqa: F811
    c = login(inv_env, "admin")
    r = c.post("/api/process", files={"file": ("a.png", astronaut_bytes)}, data={"enhance": "true"})
    assert r.status_code == 200 and r.json()["ai_options"] == []
    assert "jacket" not in ai_on[-1]["prompt"]
    n = len(ai_on)
    r = c.post("/api/process", files={"file": ("a.png", astronaut_bytes)}, data={"enhance": "true", "clothing": "true"})
    assert r.status_code == 200 and r.json()["ai_options"] == ["clothing"]
    # ADR-030: zwei Aufrufe – erst die normale Veredelung, dann die Kleidung auf deren Basis
    assert len(ai_on) == n + 2 and "jacket" not in ai_on[-2]["prompt"]
    assert "jacket" in ai_on[-1]["prompt"] and "skin tone" in ai_on[-1]["prompt"]
    assert sorted(r.json()["ai_versions"]) == ["ai", "clothing"]
    assert c.post("/api/process", files={"file": ("a.png", astronaut_bytes)},
                  data={"clothing": "true"}).status_code == 400          # nie ohne KI-Veredelung


def test_clothing_prompt_configurable(inv_env, astronaut_bytes, ai_on):  # noqa: F811
    c = login(inv_env, "admin")
    assert c.put("/api/admin/settings", json={"ai_clothing_prompt": "Grey sweater only."}).status_code == 200
    c.post("/api/process", files={"file": ("a.png", astronaut_bytes)}, data={"enhance": "true", "clothing": "true"})
    assert ai_on[-1]["prompt"] == "Grey sweater only."  # Kleidungsschritt bekommt nur die Kleidungsvorgabe


def test_invites_never_change_clothing(inv_env, astronaut_bytes, ai_on, no_blocking):  # noqa: F811
    c = login(inv_env, "admin")
    token, _ = make_invite(c)
    upload(guest(token), astronaut_bytes)
    assert ai_on and "jacket" not in ai_on[-1]["prompt"]
    assert TestClient(api.app).get("/api/self-service").status_code == 200
