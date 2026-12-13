"""SP-65: Master und Versionen (ADR-027).

Master = bereinigte, freigestellte Vorlage eines Portraits (``cutout.png`` + optional ``adjust.json``): ausgerichtet,
Belichtung/Weißabgleich normalisiert. Versionen ohne KI (Format, Größe, DPI, Hintergrund, Retusche) berechnet
``render.py`` beim Abruf – sie sind immer aktuell. KI-Versionen (Veredelung, optional Kleidungswechsel) werden hier aus
dem Master mit dem aktuellen Standard-Hintergrund erzeugt und als ``enhanced.jpg`` gespeichert. Ihre Grundlage
(Hintergrund, Prompt-Prüfsumme, Kleidung) steht in ``meta.json`` unter ``ai_basis``; weicht sie vom aktuellen Stand ab,
gilt die KI-Version als veraltet und kann neu erzeugt werden.

Eingabe/Ausgabe: Job-Ordner + Konfiguration; schreibt nur ``enhanced.jpg`` und ``meta.json``.
Grenzen: KI-Aufruf über ``pipeline.enhance_openai`` (Netz, Kosten); Fehler werden gemeldet, der Master bleibt unberührt.
Hautton/Identität: der Prompt verbietet Änderungen daran (enhance_openai.safe_prompt); Kleidungswechsel nur, wenn
ausdrücklich gewählt (ADR-022).
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import numpy as np

from .pipeline import compose
from .pipeline.io import encode_image
from .render import load_rgba


def prompt_hash(prompt: str) -> str:
    return hashlib.sha256(" ".join((prompt or "").split()).encode()).hexdigest()[:16]


def basis(background: str, prompt: str, clothing: bool, clothing_label: str = "") -> dict:
    """Grundlage einer KI-Version: daraus wird „veraltet“ abgeleitet. ``clothing_label`` (z. B. „Sakko & Hemd“) ist nur
    die Anzeige in der Galerie und zählt nicht für „veraltet“ (die Vorgabe selbst steckt in der Prompt-Prüfsumme)."""
    b = {"background": background, "prompt": prompt_hash(prompt), "clothing": bool(clothing)}
    if clothing and clothing_label:
        b["clothing_label"] = clothing_label
    return b


def clothing_label(meta: dict, fallback: str) -> str | None:
    """Galerie-Label der Kleidungs-Version: das bei der Erzeugung gemerkte Label, sonst ``fallback``; None ohne
    Kleidungswechsel."""
    if not (meta.get("ai_enhanced") and uses_clothing(meta)):
        return None
    return (meta.get("ai_basis") or {}).get("clothing_label") or fallback or "Kleidung"


def read_meta(job_dir: Path) -> dict:
    try:
        return json.loads((job_dir / "meta.json").read_text())
    except (OSError, ValueError):
        return {}


def has_ai(job_dir: Path) -> bool:
    return (job_dir / "enhanced.jpg").exists()


def uses_clothing(meta: dict) -> bool:
    return "clothing" in (meta.get("ai_options") or [])


def ai_state(job_dir: Path, current: dict) -> dict | None:
    """None ohne KI-Version, sonst {outdated, reasons, basis, created}. ``current`` = basis() mit dem heutigen Stand
    (Hintergrund, Prompt der Gruppe [+ Kleidung, falls die Version mit Kleidung erzeugt wurde])."""
    if not has_ai(job_dir):
        return None
    meta = read_meta(job_dir)
    old = meta.get("ai_basis")
    reasons = []
    if old is None:
        # Ältere KI-Versionen (vor SP-65): nur der Hintergrund ist bekannt
        if meta.get("background") and meta["background"] != current["background"]:
            reasons.append("Standard-Hintergrund geändert")
        else:
            reasons.append("Grundlage unbekannt (vor Version 1.1 erzeugt)")
    else:
        if old.get("background") != current["background"]:
            reasons.append("Standard-Hintergrund geändert")
        if old.get("prompt") != current["prompt"]:
            reasons.append("KI-Anweisung bzw. Kleidungsvorgabe geändert")
    return {"outdated": bool(reasons), "reasons": reasons, "basis": old,
            "clothing": uses_clothing(meta), "created": meta.get("ai_generated") or meta.get("created")}


def master_rgb(job_dir: Path, bg_name: str, backgrounds_dir: Path) -> np.ndarray:
    """Master auf Hintergrund, volles Format, OHNE Nachjustierung (die wendet render.py später auf die KI-Version
    genauso an wie auf den Master – sonst würde sie doppelt wirken)."""
    rgba = load_rgba(job_dir / "cutout.png")
    h, w = rgba.shape[:2]
    bg = compose.render_background(bg_name, w, h, backgrounds_dir)
    if bg is None:
        raise ValueError("KI-Versionen brauchen einen Hintergrund (Standard-Hintergrund ist transparent).")
    return compose.composite(rgba[..., :3], rgba[..., 3], bg)


def regenerate(job_dir: Path, bg_name: str, backgrounds_dir: Path, cfg, prompt: str, clothing: bool,
               enhance_fn=None, clothing_label: str = "") -> dict:
    """KI-Version aus dem Master neu erzeugen. Rückgabe: usage-Dict für ai_usage (ok/error/Tokens).
    Wirft bei KI-Fehlern NICHT – der Master bleibt, die alte KI-Version auch (Aufrufer meldet den Fehler)."""
    if enhance_fn is None:
        from .pipeline import enhance_openai
        enhance_fn = enhance_openai.enhance
    rgb = master_rgb(job_dir, bg_name, backgrounds_dir)
    usage: dict = {"model": cfg.openai_image_model}
    try:
        out = enhance_fn(rgb, cfg.openai_api_key, cfg.openai_image_model, prompt, usage_out=usage)
    except Exception as exc:  # noqa: BLE001 – externer Dienst: jeder Fehler wird gemeldet, nichts überschrieben
        usage.update(ok=False, error=str(exc)[:300])
        return usage
    usage["ok"] = True
    tmp = job_dir / "enhanced.jpg.tmp"
    tmp.write_bytes(encode_image(np.ascontiguousarray(out), "JPEG", quality=95, ai_edited=True))
    tmp.replace(job_dir / "enhanced.jpg")  # atomar: Abrufe sehen nie eine halbe Datei
    meta = read_meta(job_dir)
    meta.update(ai_enhanced=True, ai_options=["clothing"] if clothing else [],
                ai_basis=basis(bg_name, prompt, clothing, clothing_label),
                ai_generated=time.time())
    (job_dir / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    return usage


def remove_ai(job_dir: Path) -> None:
    """KI-Version verwerfen – danach gilt wieder der Master."""
    (job_dir / "enhanced.jpg").unlink(missing_ok=True)
    meta = read_meta(job_dir)
    for k in ("ai_basis", "ai_generated"):
        meta.pop(k, None)
    meta.update(ai_enhanced=False, ai_options=[])
    (job_dir / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
