"""SP-01: Bild laden und vereinheitlichen.

Eingabe: Bytes eines Handyfotos (JPEG/PNG/HEIC*/WebP).  Ausgabe: RGB-Array (uint8, HxWx3).
- Wendet die EXIF-Orientierung an (Handys speichern oft hochkant als quer + EXIF-Flag).
- Verkleinert auf ``max_input_side`` (spart Rechenzeit; 2048 px reichen für 1024er Ausgabe).
*HEIC/HEIF (iPhone, SP-19) über pillow-heif; fehlt das Paket, kommt eine verständliche Fehlermeldung.
"""
from __future__ import annotations

import io
import warnings

import numpy as np
from PIL import Image, ImageOps

try:  # SP-19: HEIC/HEIF als Pillow-Format registrieren (optional, siehe requirements.txt)
    from pillow_heif import register_heif_opener
    register_heif_opener()
    HEIF = True
except ImportError:  # pragma: no cover – nur ohne pillow-heif
    HEIF = False


class InputError(ValueError):
    """Bild kann nicht gelesen werden – wird von der API als 400 an den Nutzer gemeldet."""


# SP-95: Pillow warnt erst ab ~89 MP und bricht ab ~179 MP ab – für 8 GB RAM zu spät. Eigene Grenze (unten) prüft
# die Größe aus dem Dateikopf, BEVOR dekodiert wird; die Warnung wird zum Fehler (Sicherheitsnetz).
DEFAULT_MAX_PIXELS = 64_000_000
PHOTO_FORMATS = ("JPEG", "PNG", "WEBP", "HEIF", "AVIF")


def load_image(data: bytes, max_side: int, max_pixels: int = DEFAULT_MAX_PIXELS) -> np.ndarray:
    try:
        # SP-95: nur Fotoformate – seltene Dekoder (TIFF, PSD, ICNS …) sind die häufigste Quelle von Pillow-Lücken
        # (z. B. CVE-2026-137940 über präparierte TIFF). JPEG schließt MPO (Mehrbild-JPEG mancher Handys) ein.
        img = Image.open(io.BytesIO(data), formats=PHOTO_FORMATS)   # liest nur den Kopf (Größe), keine Bildpunkte
    except Exception as exc:  # PIL wirft je nach Format unterschiedliche Fehler
        if not HEIF and data[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1", b"ftyphevc"):
            raise InputError("HEIC-Fotos werden hier nicht unterstützt – bitte als JPEG senden.") from exc
        raise InputError(f"Bild konnte nicht gelesen werden: {exc}") from exc
    if img.width * img.height > max_pixels:
        raise InputError(f"Bild ist zu groß ({img.width}×{img.height} Bildpunkte, höchstens "
                         f"{max_pixels / 1e6:.0f} MP) – bitte in normaler Kamera-Auflösung aufnehmen.")
    if img.format == "JPEG":
        # JPEG direkt verkleinert dekodieren (1/2, 1/4, 1/8): spart bei 48-MP-Fotos mehrere hundert MB
        img.draft("RGB", (max_side, max_side))
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img = ImageOps.exif_transpose(img)  # Orientierung "einbrennen" (dekodiert das Bild)
    except Exception as exc:  # PIL wirft je nach Format unterschiedliche Fehler
        if not HEIF and data[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1", b"ftyphevc"):
            raise InputError("HEIC-Fotos werden hier nicht unterstützt – bitte als JPEG senden.") from exc
        raise InputError(f"Bild konnte nicht gelesen werden: {exc}") from exc
    img = img.convert("RGB")
    scale = max_side / max(img.size)
    if scale < 1:
        img = img.resize((round(img.width * scale), round(img.height * scale)), Image.Resampling.LANCZOS)
    return np.asarray(img).copy()


# KI-Kennzeichnung (SP-44, EU AI Act Art. 50): IPTC "Digital Source Type" im XMP-Paket. Wir verwenden
# "compositeWithTrainedAlgorithmicMedia" (echtes Foto, mit generativer KI bearbeitet), nicht
# "trainedAlgorithmicMedia" (vollständig KI-erzeugt). Lesbar z. B. mit exiftool -XMP-iptcExt:DigitalSourceType.
AI_SOURCE_TYPE = "http://cv.iptc.org/newscodes/digitalsourcetype/compositeWithTrainedAlgorithmicMedia"
_XMP_AI = (
    '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>'
    '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
    '<rdf:Description rdf:about="" xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/"'
    ' xmlns:dc="http://purl.org/dc/elements/1.1/">'
    f'<Iptc4xmpExt:DigitalSourceType>{AI_SOURCE_TYPE}</Iptc4xmpExt:DigitalSourceType>'
    '<dc:description><rdf:Alt><rdf:li xml:lang="x-default">Mit generativer KI bearbeitet (Portrait-Studio)'
    '</rdf:li></rdf:Alt></dc:description>'
    '</rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end="w"?>'
)


_AI_MARK = AI_SOURCE_TYPE.encode()


def is_ai_marked(data: bytes) -> bool:
    """True, wenn fertige Bildbytes die KI-Kennzeichnung (SP-44) tragen. Genutzt für Header und Druckbogen-Hinweis
    (SP-69/81), damit die Kennzeichnung an genau einer Stelle (``encode_image``) entschieden wird."""
    return _AI_MARK in data


def encode_image(rgb_or_rgba: np.ndarray, fmt: str = "JPEG", quality: int = 92, dpi: int | None = None,
                 ai_edited: bool = False) -> bytes:
    """Array -> Dateibytes. RGBA nur für PNG/WebP sinnvoll (JPEG hat kein Alpha).
    dpi: Auflösung in den Metadaten (JFIF/pHYs) – wichtig für Druck/Etiketten (SP-35).
    ai_edited: XMP-Kennzeichnung "mit generativer KI bearbeitet" einbetten (SP-44). Sonst keine Metadaten
    (EXIF/GPS des Handyfotos werden nie übernommen – das Array trägt keine)."""
    img = Image.fromarray(rgb_or_rgba)
    if fmt.upper() == "JPEG" and img.mode == "RGBA":
        img = img.convert("RGB")
    buf = io.BytesIO()
    extra: dict = {"dpi": (dpi, dpi)} if dpi else {}
    if ai_edited:
        if fmt.upper() == "PNG":
            from PIL.PngImagePlugin import PngInfo
            info = PngInfo()
            info.add_itxt("XML:com.adobe.xmp", _XMP_AI)
            extra["pnginfo"] = info
        else:
            extra["xmp"] = _XMP_AI.encode("utf-8")
    img.save(buf, format=fmt, quality=quality, optimize=True, **extra)
    return buf.getvalue()
