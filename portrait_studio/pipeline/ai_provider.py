"""SP-77: Auswahl der Bild-KI – OpenAI (aktiv, Standard) oder lokale KI über ComfyUI (vorbereitet).

Alle Aufrufer (Pipeline beim Upload, versions.regenerate) holen sich hier die Funktion mit EINER Signatur:
``fn(rgb, api_key, model, prompt, usage_out=None, refs=None) -> rgb``. So bleibt der Rest der App unabhängig vom
Anbieter. ``cfg`` ist die effektive Konfiguration aus ``api._ai_cfg()`` (Einstellungen vor .env) mit den Feldern
``ai_provider``, ``local_ai_url``, ``local_ai_workflow``, ``local_ai_timeout``.

OpenAI-Funktionen werden erst beim Aufruf aus ``enhance_openai`` geholt (Tests ersetzen sie dort per monkeypatch).
Der Hauptschalter (``openai_enabled`` = „KI-Veredelung an/aus“) gilt für alle Anbieter.
"""
from __future__ import annotations

from . import enhance_local, enhance_openai


def is_local(cfg) -> bool:
    return getattr(cfg, "ai_provider", "openai") in enhance_local.TEMPLATES


def available(cfg) -> bool:
    """Veredelung anbietbar? OpenAI: Schalter + Key; lokal: Schalter + Server-Adresse."""
    if is_local(cfg):
        return bool(cfg.openai_enabled and cfg.local_ai_url)
    return enhance_openai.available(cfg)


def unavailable_reason(cfg) -> str:
    if is_local(cfg):
        if not cfg.openai_enabled:
            return "KI-Veredelung ist durch die Administration ausgeschaltet."
        return "Lokale KI nicht konfiguriert (keine Server-Adresse)."
    return enhance_openai.unavailable_reason(cfg)


def model_name(cfg) -> str:
    """Für ai_usage: Modell bzw. lokaler Anbieter (lokal: keine Token-Kosten)."""
    return f"lokal:{cfg.ai_provider}" if is_local(cfg) else cfg.openai_image_model


def workflow(cfg) -> str:
    """Hinterlegter Workflow oder die mitgelieferte Vorlage des Anbieters."""
    return (getattr(cfg, "local_ai_workflow", "") or "").strip() or enhance_local.default_workflow(cfg.ai_provider)


def enhance_fn(cfg):
    """Bearbeitungsfunktion des aktiven Anbieters (gleiche Signatur für beide)."""
    if not is_local(cfg):
        def openai_fn(rgb, key, model, prompt=None, usage_out=None, refs=None):
            extra = {"refs": refs} if refs else {}
            return enhance_openai.enhance(rgb, key, model, prompt, usage_out=usage_out, **extra)
        return openai_fn

    def local_fn(rgb, key, model, prompt=None, usage_out=None, refs=None):  # key/model: nur Signatur-Gleichheit
        return enhance_local.enhance(rgb, cfg.local_ai_url, workflow(cfg), enhance_openai.safe_prompt(prompt),
                                     refs=refs, usage_out=usage_out, timeout=cfg.local_ai_timeout)
    return local_fn
