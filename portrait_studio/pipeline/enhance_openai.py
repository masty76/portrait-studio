"""SP-11 (vorbereitet): Optionale generative Veredelung über die OpenAI Images API.

STANDARD: AUS. Nur aktiv, wenn der Hauptschalter ``PS_OPENAI_ENABLED`` an ist, ein API-Key
gesetzt ist UND der Aufrufer ``enhance=True`` anfordert (Opt-in pro Foto).
Achtung (ADR-001): Generative Modelle können Gesichtszüge verändern; das Ergebnis wird daher
als "KI-bearbeitet" gekennzeichnet (meta.ai_enhanced). Fotos verlassen das eigene Netz (Datenschutz!).
Eingabe ist das *fertige* Bild inkl. Hintergrund (nicht der Vordergrund): generierte Pixel sind
leicht verschoben und passen nicht mehr zur Alpha-Maske (Fehler 2026-11-10: Geisterflecken).
Format: auf das API-Format 2:3 (1024x1536) symmetrisch mit Randpixeln aufgefüllt statt gestaucht,
danach exakt zurückgeschnitten. ``input_fidelity="high"`` (nur gpt-image-1*) hält Gesichtszüge enger am Original.
Offen (SP-11): unverändertes Ergebnis zusätzlich speichern; Identitätsprüfung (Gesichts-Embedding).
Datenschutz (2026-11-11): an OpenAI gehen NUR Bildpunkte (neu kodiertes PNG ohne EXIF/GPS, fester
Dateiname "portrait.png") und der Gruppen-Prompt – nie Name, Personalnummer, Gruppe als Text oder ``user``-Feld.
Prompts mit {Platzhaltern} werden nicht ausgefüllt (siehe ``safe_prompt``).
SP-33: Token-Verbrauch je Aufruf (``usage_out``), Modell-Liste und Kostenabfrage (Admin-Key) für die Einstellungen.
Ein Restguthaben liefert OpenAI über keine offizielle API – nur Kosten (organization/costs, Admin-Key nötig).
"""
from __future__ import annotations

import base64
import io

import numpy as np
from PIL import Image

# Standard-Prompt; die Prompts je Gruppe stehen in den Admin-Einstellungen (appsettings.PROMPT_*)
PROMPT = (
    "Professional studio headshot retouch of this exact person. Keep the face, identity, "
    "hairstyle, skin tone, expression and clothing unchanged. Only even out lighting, "
    "reduce harsh shadows and noise. Keep the background exactly as is."
)


def safe_prompt(prompt: str | None) -> str:
    """Prompt für OpenAI: leer -> Standard. Es wird nie etwas eingesetzt (kein .format), damit kein Name o. ä.
    aus Vorlagen in die Anfrage gelangt."""
    return (prompt or "").strip() or PROMPT


def available(cfg) -> bool:
    """Veredelung anbietbar? (Hauptschalter an + Key vorhanden). ``cfg``: Settings."""
    return bool(cfg.openai_enabled and cfg.openai_api_key)


def unavailable_reason(cfg) -> str:
    if not cfg.openai_enabled:
        return "KI-Veredelung ist durch die Administration ausgeschaltet."
    return "KI-Veredelung nicht konfiguriert (kein OpenAI-Key)."


API_W, API_H = 1024, 1536  # von gpt-image unterstütztes Hochformat (2:3)


def _pad_to_api(rgb: np.ndarray) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """Auf 2:3 erweitern (Randpixel wiederholen), Box (x0, y0, w, h) des Originals zurückgeben."""
    h, w = rgb.shape[:2]
    if h / w < API_H / API_W:                    # zu breit -> oben/unten auffüllen
        ph = round(w * API_H / API_W) - h
        top = ph // 2
        padded = np.pad(rgb, ((top, ph - top), (0, 0), (0, 0)), mode="edge")
        return padded, (0, top, w, h)
    pw = round(h * API_W / API_H) - w            # zu hoch -> links/rechts auffüllen
    left = pw // 2
    padded = np.pad(rgb, ((0, 0), (left, pw - left), (0, 0)), mode="edge")
    return padded, (left, 0, w, h)


def _crop_back(out: np.ndarray, box: tuple[int, int, int, int], padded_shape: tuple[int, int]) -> np.ndarray:
    """Antwortbild (API-Größe) auf gepaddete Größe skalieren und Original-Box ausschneiden."""
    ph, pw = padded_shape
    big = np.asarray(Image.fromarray(out).resize((pw, ph), Image.Resampling.LANCZOS))
    x0, y0, w, h = box
    return big[y0:y0 + h, x0:x0 + w].copy()


def enhance(rgb: np.ndarray, api_key: str, model: str, prompt: str | None = None,
            usage_out: dict | None = None, refs: list[bytes] | None = None,
            base_url: str | None = None) -> np.ndarray:
    """Fertiges RGB-Portrait veredeln; Rückgabe gleiche Größe. Wirft bei API-Fehlern (Aufrufer fängt).
    usage_out: wird mit dem Token-Verbrauch laut API gefüllt (input/output/total_tokens).
    refs (SP-76): PNG-Bytes von Kleidungs-Vorgabebildern (Gesicht schon entfernt). Sie gehen NACH dem Portrait an
    die API – das erste Bild ist das zu bearbeitende und wird mit der höchsten Treue erhalten.
    base_url (SP-105): anderer Dienst mit OpenAI-kompatibler Bild-Schnittstelle; None = OpenAI selbst."""
    from openai import OpenAI  # erst hier importieren – Pipeline läuft auch ohne Netz

    client = OpenAI(api_key=api_key, timeout=120, **({"base_url": base_url} if base_url else {}))
    padded, box = _pad_to_api(rgb)
    buf = io.BytesIO()
    Image.fromarray(padded).resize((API_W, API_H), Image.Resampling.LANCZOS).save(buf, format="PNG")
    buf.name = "portrait.png"  # SDK braucht Dateinamen für den Multipart-Upload
    buf.seek(0)
    # input_fidelity gibt es nur bei gpt-image-1*; gpt-image-2 lehnt den Parameter ab (400)
    extra = {"input_fidelity": "high"} if model.startswith("gpt-image-1") else {}
    image = buf
    if refs:
        image = [buf]
        for i, data in enumerate(refs, 1):
            r = io.BytesIO(data)
            r.name = f"kleidung-{i}.png"   # neutraler Dateiname, keine Namen/Nummern
            image.append(r)
    res = client.images.edit(model=model, image=image, prompt=safe_prompt(prompt), size=f"{API_W}x{API_H}", **extra)
    if usage_out is not None and getattr(res, "usage", None) is not None:
        u = res.usage
        usage_out.update(input_tokens=u.input_tokens or 0, output_tokens=u.output_tokens or 0,
                         total_tokens=u.total_tokens or 0)
    out = np.asarray(Image.open(io.BytesIO(base64.b64decode(res.data[0].b64_json))).convert("RGB"))
    return _crop_back(out, box, padded.shape[:2])


def list_image_models(api_key: str) -> list[str]:
    """Bildmodelle, die dieser Key nutzen darf (prüft zugleich den Key). Wirft bei Fehlern."""
    from openai import OpenAI
    ids = [m.id for m in OpenAI(api_key=api_key, timeout=20).models.list()]
    return sorted((i for i in ids if i.startswith(("gpt-image", "dall-e"))), reverse=True)


def month_costs(admin_key: str, start_ts: int) -> dict:
    """Kosten seit start_ts laut OpenAI (GET /v1/organization/costs, braucht einen Admin-Key).
    Rückgabe {"amount": float, "currency": str}. Wirft bei Fehlern."""
    import httpx
    total, currency, page = 0.0, "usd", None
    with httpx.Client(timeout=20, headers={"Authorization": f"Bearer {admin_key}"}) as client:
        for _ in range(10):  # max. 10 Seiten à 31 Tage
            params = {"start_time": start_ts, "bucket_width": "1d", "limit": 31}
            if page:
                params["page"] = page
            r = client.get("https://api.openai.com/v1/organization/costs", params=params)
            r.raise_for_status()
            j = r.json()
            for bucket in j.get("data", []):
                for res in bucket.get("results", []):
                    amt = res.get("amount") or {}
                    total += float(amt.get("value") or 0)
                    currency = amt.get("currency") or currency
            if not j.get("has_more"):
                break
            page = j.get("next_page")
    return {"amount": round(total, 4), "currency": currency}
