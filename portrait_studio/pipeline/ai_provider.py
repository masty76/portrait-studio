"""SP-77/SP-105: Auswahl der Bild-KI – Cloud (OpenAI oder ein anderer OpenAI-kompatibler Dienst) oder lokal (ComfyUI).

Alle Aufrufer (Pipeline beim Upload, versions.regenerate) holen sich hier die Funktion mit EINER Signatur:
``fn(rgb, api_key, model, prompt, usage_out=None, refs=None) -> rgb``. So bleibt der Rest der App unabhängig vom
Anbieter. ``cfg`` ist die effektive Konfiguration aus ``api._ai_cfg()`` (Einstellungen vor .env) mit den Feldern
``ai_provider``, ``local_ai_url``, ``local_ai_workflow``, ``local_ai_timeout``, ``ai_compat_url/_key/_model``.

``INFO`` beschreibt je Anbieter die Art (cloud/local) und den Lizenz-/Datenschutzhinweis, den die Einstellungen beim
Modell anzeigen (Q20: die App informiert, der Betreiber entscheidet – z. B. ob seine Nutzung „nicht-kommerziell“ ist).
Regeln für alle Anbieter: nur Bildpunkte + Prompt, nie Namen (ADR-014, ``safe_prompt``); Ergebnis wird als KI-bearbeitet
gekennzeichnet (SP-44); neues Modell vor dem Umschalten mit dem Testkorpus vergleichen (Hautton-Fairness).

OpenAI-Funktionen werden erst beim Aufruf aus ``enhance_openai`` geholt (Tests ersetzen sie dort per monkeypatch).
Der Hauptschalter (``openai_enabled`` = „KI-Veredelung an/aus“) gilt für alle Anbieter.
"""
from __future__ import annotations

from . import enhance_local, enhance_openai

INFO: dict[str, dict[str, str]] = {
    "openai": {
        "kind": "cloud",
        "license": "Cloud-Dienst von OpenAI (USA): Fotos verlassen das eigene Netz. Es gelten die Nutzungs- und "
                   "Datenschutzbedingungen von OpenAI (Auftragsverarbeitung prüfen).",
        "url": "https://openai.com/policies/",
    },
    "openai-compat": {
        "kind": "cloud",
        "license": "Cloud-Dienst Ihrer Wahl: Fotos gehen an diesen Anbieter. Vertrag zur Auftragsverarbeitung, "
                   "Serverstandort und Lizenz des dort laufenden Modells bitte beim Anbieter prüfen.",
        "url": "",
    },
    "comfyui-qwen": {
        "kind": "local",
        "license": "Qwen-Image-Edit: Apache-2.0 – auch kommerziell nutzbar. Läuft im eigenen Netz.",
        "url": "https://huggingface.co/Qwen/Qwen-Image-Edit-2509",
    },
    "comfyui-flux": {
        "kind": "local",
        "license": "FLUX.1 Kontext [dev]: FLUX.1 [dev] Non-Commercial License – nur nicht-kommerzielle Nutzung, "
                   "kommerziell braucht es eine Lizenz von Black Forest Labs. Ob Ihre Nutzung nicht-kommerziell "
                   "ist, prüfen Sie bitte anhand des Lizenztexts. Läuft im eigenen Netz.",
        "url": "https://huggingface.co/black-forest-labs/FLUX.1-Kontext-dev",
    },
    "comfyui-custom": {
        "kind": "local",
        "license": "Eigener Workflow: Die Lizenz hängt von den darin verwendeten Modellen ab – bitte selbst prüfen. "
                   "Läuft im eigenen Netz.",
        "url": "",
    },
}


def provider(cfg) -> str:
    p = getattr(cfg, "ai_provider", "openai") or "openai"
    return p if p in INFO else "openai"


def is_local(cfg) -> bool:
    return INFO[provider(cfg)]["kind"] == "local"


def _compat_ready(cfg) -> tuple[bool, str]:
    if not getattr(cfg, "ai_compat_url", ""):
        return False, "Cloud-Dienst nicht konfiguriert (keine Adresse)."
    if not getattr(cfg, "ai_compat_key", None):
        return False, "Cloud-Dienst nicht konfiguriert (kein API-Key)."
    if not getattr(cfg, "ai_compat_model", ""):
        return False, "Cloud-Dienst nicht konfiguriert (kein Modell)."
    return True, ""


def available(cfg) -> bool:
    """Veredelung anbietbar? OpenAI: Schalter + Key; anderer Cloud-Dienst: Schalter + Adresse/Key/Modell;
    lokal: Schalter + Server-Adresse (+ Workflow beim eigenen Workflow)."""
    p = provider(cfg)
    if p == "openai":
        return enhance_openai.available(cfg)
    if not cfg.openai_enabled:
        return False
    if p == "openai-compat":
        return _compat_ready(cfg)[0]
    return bool(cfg.local_ai_url and workflow(cfg))


def unavailable_reason(cfg) -> str:
    p = provider(cfg)
    if p == "openai":
        return enhance_openai.unavailable_reason(cfg)
    if not cfg.openai_enabled:
        return "KI-Veredelung ist durch die Administration ausgeschaltet."
    if p == "openai-compat":
        return _compat_ready(cfg)[1]
    if not cfg.local_ai_url:
        return "Lokale KI nicht konfiguriert (keine Server-Adresse)."
    return "Lokale KI: eigener Workflow fehlt."


def model_name(cfg) -> str:
    """Für ai_usage: Modell bzw. lokaler Anbieter (lokal: keine Token-Kosten)."""
    p = provider(cfg)
    if p == "openai-compat":
        return f"cloud:{cfg.ai_compat_model}"
    return f"lokal:{p}" if is_local(cfg) else cfg.openai_image_model


def workflow(cfg) -> str:
    """Hinterlegter Workflow oder die mitgelieferte Vorlage des Anbieters ("" beim eigenen Workflow ohne Eintrag)."""
    own = (getattr(cfg, "local_ai_workflow", "") or "").strip()
    p = provider(cfg)
    if own or p not in enhance_local.TEMPLATES:
        return own
    return enhance_local.default_workflow(p)


def enhance_fn(cfg):
    """Bearbeitungsfunktion des aktiven Anbieters (gleiche Signatur für alle)."""
    p = provider(cfg)
    if p == "openai-compat":
        # key/model der Aufrufer gehören zu OpenAI – hier gelten Key, Modell und Adresse des gewählten Dienstes
        def compat_fn(rgb, key, model, prompt=None, usage_out=None, refs=None):
            extra = {"refs": refs} if refs else {}
            return enhance_openai.enhance(rgb, cfg.ai_compat_key, cfg.ai_compat_model, prompt, usage_out=usage_out,
                                          base_url=cfg.ai_compat_url, **extra)
        return compat_fn
    if not is_local(cfg):
        def openai_fn(rgb, key, model, prompt=None, usage_out=None, refs=None):
            extra = {"refs": refs} if refs else {}
            return enhance_openai.enhance(rgb, key, model, prompt, usage_out=usage_out, **extra)
        return openai_fn

    def local_fn(rgb, key, model, prompt=None, usage_out=None, refs=None):  # key/model: nur Signatur-Gleichheit
        return enhance_local.enhance(rgb, cfg.local_ai_url, workflow(cfg), enhance_openai.safe_prompt(prompt),
                                     refs=refs, usage_out=usage_out, timeout=cfg.local_ai_timeout)
    return local_fn
