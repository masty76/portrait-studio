"""SP-23 Teil 2: Einstellungen, die Admins im Browser ändern (Tabelle ``app_settings`` in data/portrait.db).

Schlüssel/Wert (Text). Was hier fehlt, kommt aus ``DEFAULTS`` bzw. ``config.settings`` (.env).
Geheimnisse (SMTP-Passwort) werden mit Fernet (AES-128-CBC + HMAC) verschlüsselt gespeichert; der Schlüssel
``PS_SECRET_KEY`` steht nur in ``.env`` (600). Ein DB-Leck allein verrät so kein Passwort. Die API gibt
Geheimnisse nie zurück, nur "gesetzt ja/nein" (write-only).
"""
from __future__ import annotations

import re
import sqlite3

from . import msg_texts

SCHEMA = "CREATE TABLE IF NOT EXISTS app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);"

# Standard-Prompts für die OpenAI-Veredelung, je Gruppe einstellbar (2026-11-10).
PROMPT_STAFF = (
    "Professional studio headshot retouch of this exact person. Keep the face, identity, "
    "hairstyle, skin tone, expression and clothing unchanged. Only even out lighting, "
    "reduce harsh shadows and noise. Keep the background exactly as is."
)
# Bewohnende: Bilder dienen der Identifikation (Medikamentenbehälter, Dokumentation) -> Wiedererkennbarkeit vor Schönheit
PROMPT_RESIDENTS = (
    "Clear, natural identification photo of this exact person. Keep the face, identity, facial features, "
    "wrinkles, skin tone, hairstyle, glasses and expression completely unchanged so the person is easy to "
    "recognise. Only even out lighting, reduce harsh shadows and noise. Do not beautify or smooth the skin. "
    "Keep the background exactly as is."
)

# SP-54 (Q17): Freistellungsmodell im Admin-Bereich wählbar. Nur im Korpus geprüfte Modelle (ADR-017, SP-113/ADR-043).
SEG_MODELS: dict[str, str] = {
    "birefnet-general-lite": "Qualität (BiRefNet-lite, ca. 6 s, bis ~6.7 GB Spitze)",
    "isnet-general-use": "Tempo (isnet, ca. 1 s, ~1.4 GB)",
    "modnet": "Sparsam (MODNet, ca. 0.3 s, ~0.8 GB)",
}

SOURCE_URL_DEFAULT = "https://github.com/masty76/portrait-studio"

DEFAULTS: dict[str, str] = {
    "seg_model": "",               # SP-54: leer = config.seg_model (.env PS_SEG_MODEL)
    # SP-33 Bild-KI: leer = Werte aus .env (PS_OPENAI_ENABLED, OPENAI_API_KEY, PS_OPENAI_IMAGE_MODEL)
    "ai_enabled": "",              # "1" an | "0" aus | "" wie .env
    "require_2fa_admin": "0",      # SP-42c: Admin-Funktionen nur mit eingerichteter 2FA
    "ai_provider": "openai",       # aktiv: OpenAI; lokale KI (ComfyUI) vorbereitet (SP-77), siehe PROVIDERS
    # SP-77 lokale Bild-KI (ComfyUI auf eigenem GPU-Rechner): Adresse, eigener Workflow je Modell (leer = Vorlage)
    "local_ai_url": "",
    "local_ai_workflow_qwen": "",
    "local_ai_workflow_flux": "",
    "local_ai_timeout": "",
    "local_ai_workflow_custom": "",  # SP-105: eigener ComfyUI-Workflow (beliebiges Modell, Pflicht für comfyui-custom)
    # SP-105: Cloud-Dienst mit OpenAI-kompatibler Bild-Schnittstelle (Adresse, Modell; Key unter SECRETS)
    "ai_compat_url": "",
    "ai_compat_model": "",
    "ai_model": "",
    "external_url": "",            # z. B. https://portrait.example.org – für Links in Mails/WhatsApp
    # SP-100 AGPL §13: wohin „Quellcode (AGPL-3.0)“ führt; leer = SOURCE_URL_DEFAULT. Wer den Code ändert, trägt
    # hier das eigene Repository ein (Pflicht nach AGPL §13 für Nutzer über das Netzwerk).
    "source_url": "",
    # SP-58a: Name der Organisation – auf Einladungs-/Anfrageseite und als {organisation} in Nachrichten
    "org_name": "",
    # Q21 (2026-12-26): sichtbare KI-Zeile im Druckbogen – Standard aus (Druckbögen nur intern). Die
    # maschinenlesbare Kennzeichnung (PDF-/Bild-Metadaten) und das Etikett in der Galerie bleiben immer.
    "print_ai_note": "0",
    "trusted_proxies": "",         # leer -> config.trusted_proxies
    "prompt_mitarbeitende": PROMPT_STAFF,
    "prompt_bewohnende": PROMPT_RESIDENTS,
    "smtp_host": "",
    "smtp_port": "587",
    "smtp_security": "starttls",   # starttls | ssl | none
    "smtp_user": "",
    "smtp_from": "",
    "mail_subject": "Dein Portrait-Foto",
    "mail_body": ("Hallo {name}\n\nBitte nimm über diesen Link dein Portrait-Foto auf – direkt mit dem Handy, "
                  "ohne Anmeldung:\n{link}\n\nDer Link ist bis {gueltig_bis} gültig und kann einmal verwendet "
                  "werden.\n\nVielen Dank!"),
    "whatsapp_text": "Hallo {name}, hier kannst du dein Portrait-Foto aufnehmen (gültig bis {gueltig_bis}): {link}",
    # SP-41 "Foto veraltet": maximales Alter des neuesten freigegebenen Portraits je Gruppe (Monate)
    "stale_months_mitarbeitende": "60",
    "stale_months_bewohnende": "12",     # Identifikation (Medikamente) -> öfter erneuern
    "stale_notify": "1",                 # wöchentliche Hinweis-Mail an Admins mit E-Mail-Adresse
    "stale_auto_invite": "0",            # automatisch neuen Link senden (nur Personen mit E-Mail)
    # SP-40 Austritt: Person + Portraits werden so viele Tage nach dem Austrittsdatum gelöscht
    "exit_grace_days": "30",
    # SP-37 Erinnerungen (E-Mail), solange kein Foto abgegeben ist
    "reminders_enabled": "1",
    "reminder_first_days": "3",
    "reminder_interval_days": "4",
    "reminder_max": "3",
    "reminder_subject": "Erinnerung: Dein Portrait-Foto",
    "reminder_body": ("Hallo {name}\n\nWir haben noch kein Portrait-Foto von dir. Es dauert nur zwei Minuten – "
                      "direkt mit dem Handy, ohne Anmeldung:\n{link}\n\nDer Link ist bis {gueltig_bis} gültig. Ältere "
                      "Links aus früheren Nachrichten gelten nicht mehr.\n\nVielen Dank!"),
    # SP-38 Freigabe (Q12-Default: beide Gruppen). Ablehnung schickt neuen Link mit Grund.
    "approval_mitarbeitende": "1",
    "approval_bewohnende": "1",
    "reject_subject": "Bitte nimm dein Portrait-Foto nochmals auf",
    "reject_body": ("Hallo {name}\n\nDein Foto konnte leider nicht übernommen werden: {grund}\n\nBitte nimm über diesen "
                    "Link ein neues Foto auf:\n{link}\n\nDer Link ist bis {gueltig_bis} gültig.\n\nVielen Dank!"),
    "reject_whatsapp": ("Hallo {name}, dein Portrait-Foto konnte leider nicht übernommen werden ({grund}). "
                        "Bitte nimm hier ein neues auf: {link}"),
    # SP-24 Styling-Hinweise auf der Einladungsseite (eine Zeile = ein Punkt; leer = keine)
    "styling_hints": ("Einfarbige Kleidung in gedeckten Farben, keine feinen Muster oder großen Logos\n"
                      "Kleidung farblich nicht wie der Hintergrund (bei hellem Hintergrund kein weißes Oberteil)\n"
                      "Brille wie im Alltag tragen; Sonnenbrille, Mütze und Kopfhörer abnehmen (religiöse "
                      "Kopfbedeckung ist selbstverständlich in Ordnung)\n"
                      "Haare aus dem Gesicht, natürlicher Gesichtsausdruck – ein Lächeln ist willkommen"),
    # SP-29 Generative Zusatzoption (nur Studio, ausdrücklich pro Foto ankreuzen): Kleidung vereinheitlichen
    "ai_clothing_prompt": ("Replace only the clothing with a plain dark navy business jacket over a white shirt. "
                           "Do not change the face, identity, skin tone, hair, glasses, expression or body shape."),
    # SP-76: Kleidungsvorgabe als Beschreibung ("text", bisher) oder per Vorgabebild(ern) ("image", data/clothing_refs)
    "ai_clothing_mode": "text",
    "ai_clothing_ref_prompt": ("Dress the person from the first image in exactly the clothing shown in the other "
                               "image(s): same garment, colour, cut, fabric and logo position. Keep the face, identity, "
                               "skin tone, hair, glasses, expression, pose, body shape and background of the first "
                               "image unchanged. Take nothing else from the other images."),
    # Gallery label for the clothing version (2026-12-13), e.g. "Sakko & Hemd"; display only
    "ai_clothing_label": "Sakko & Hemd",
    # SP-28 Self-Service (/neu): "0" aus | "manual" Anfrage-Liste | "auto" Link sofort an hinterlegte E-Mail
    "self_service": "0",
    # SP-21 Prüf-Schwellen (leer = Standard aus config.py) und welche Befunde eine Abgabe blockieren
    "q_blur_threshold": "",
    "q_max_roll_deg": "",
    "q_max_yaw_ratio": "",
    "q_max_upscale": "",
    "q_eyes_open_min": "",         # SP-53
    "q_blocking": "",              # Komma-Liste von Codes; leer = invites.BLOCKING
    "q_studio_block": "0",         # "1": auch Studio-Uploads mit blockierenden Befunden ablehnen (sonst nur Hinweis)
}
# SP-21: einstellbare Prüf-Schwellen -> (Feld in config.Settings, Minimum, Maximum)
QUALITY = {
    "q_blur_threshold": ("blur_threshold", 5.0, 500.0),
    "q_max_roll_deg": ("max_roll_deg", 5.0, 45.0),
    "q_max_yaw_ratio": ("max_yaw_ratio", 0.15, 0.8),
    "q_max_upscale": ("max_upscale", 1.0, 8.0),
    "q_eyes_open_min": ("eyes_open_min", 10.0, 90.0),
}
# SP-58b (b4): Nachrichtenvorlagen je Sprache als eigene Einstellungen <schlüssel>_<sprache>, Standard = Übersetzung
DEFAULTS.update({f"{k}_{lang}": msg_texts.TEXTS[lang][k] for lang in msg_texts.LANGS for k in msg_texts.KEYS})
SECRETS = ("smtp_password", "openai_api_key", "openai_admin_key", "ai_compat_key")
# SP-105 (Q20): Anbieter-Namen; Art (Cloud/lokal) und Lizenzhinweis je Modell stehen in pipeline/ai_provider.INFO
PROVIDERS = {"openai": "OpenAI (gpt-image)",
             "openai-compat": "Cloud: anderer Dienst mit OpenAI-kompatibler Bild-Schnittstelle",
             "comfyui-qwen": "Lokal: Qwen-Image-Edit (ComfyUI)",
             "comfyui-flux": "Lokal: FLUX.1 Kontext [dev] (ComfyUI)",
             "comfyui-custom": "Lokal: eigener ComfyUI-Workflow (beliebiges Modell)"}
LOCAL_WORKFLOW_KEY = {"comfyui-qwen": "local_ai_workflow_qwen", "comfyui-flux": "local_ai_workflow_flux",
                      "comfyui-custom": "local_ai_workflow_custom"}


def message(con: sqlite3.Connection, key: str, lang: str | None) -> str:
    """SP-58b (b4): Vorlage ``key`` (z. B. "mail_body") für eine Person mit Sprache ``lang``.

    Deutsch oder ohne Sprache -> deutsche Vorlage. Sonst in dieser Reihenfolge:
    1. eigene Vorlage der Verwaltung in dieser Sprache (``mail_body_fr`` gespeichert),
    2. die mitgelieferte Übersetzung – aber nur, solange auch die deutsche Vorlage dem Standard entspricht,
    3. sonst die angepasste deutsche Vorlage: Wer den deutschen Text geändert hat (z. B. Hinweis auf einen Termin),
       soll diese Angaben nicht durch eine veraltete Standard-Übersetzung verlieren.
    """
    if lang not in msg_texts.LANGS or key not in msg_texts.KEYS:
        return get(con, key) or ""
    own = con.execute("SELECT value FROM app_settings WHERE key = ?", (f"{key}_{lang}",)).fetchone()
    if own and own[0].strip():
        return own[0]
    german = con.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
    return DEFAULTS[f"{key}_{lang}"] if german is None else german[0]


def org_name(con: sqlite3.Connection) -> str:
    """SP-58a: Organisationsname (leer = keiner). Für Gäste sichtbar – daher nur dieser eine Text, nichts Internes."""
    return (get(con, "org_name") or "").strip()


def fill(template: str, values: dict[str, str], keys: tuple[str, ...]) -> str:
    """Nur bekannte Platzhalter ersetzen (andere geschweifte Klammern bleiben stehen, kein format()-Risiko)."""
    return re.sub(r"\{(" + "|".join(map(re.escape, keys)) + r")\}", lambda m: values.get(m.group(1), ""), template)


def init(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)


def get(con: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = con.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
    if row:
        return row[0]
    return DEFAULTS.get(key, default) if default is None else default


def put(con: sqlite3.Connection, key: str, value: str) -> None:
    with con:
        con.execute("INSERT INTO app_settings (key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))


def delete(con: sqlite3.Connection, key: str) -> None:
    with con:
        con.execute("DELETE FROM app_settings WHERE key = ?", (key,))


def all_public(con: sqlite3.Connection) -> dict:
    """Alle Einstellungen für die Admin-Seite; Geheimnisse nur als ``<name>_set: bool``."""
    out = {k: get(con, k) for k in DEFAULTS}
    for k in SECRETS:
        out[f"{k}_set"] = get(con, k, "") != ""
    return out


# --- Geheimnisse ---------------------------------------------------------------------------
def _fernet(secret_key: str | None):
    if not secret_key:
        raise RuntimeError("PS_SECRET_KEY fehlt in .env – Geheimnisse können nicht gespeichert werden.")
    from cryptography.fernet import Fernet
    return Fernet(secret_key.encode())


def put_secret(con: sqlite3.Connection, key: str, value: str, secret_key: str | None) -> None:
    if not value:
        delete(con, key)
        return
    put(con, key, _fernet(secret_key).encrypt(value.encode()).decode())


def get_secret(con: sqlite3.Connection, key: str, secret_key: str | None) -> str:
    token = get(con, key, "")
    if not token:
        return ""
    return _fernet(secret_key).decrypt(token.encode()).decode()
