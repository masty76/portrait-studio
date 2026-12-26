"""SP-36: Druckbogen-PDF mit Schnittmarken – Etiketten (Medikamentenbehälter), Ausweise, Türschilder.

Ein Layout beschreibt eine Zelle in mm (Breite × Höhe), das Bildformat (4:5/1:1/2:3), welche Textzeilen unter dem Foto
stehen, Schriftgröße, Seitenränder/Abstand und Seitenformat (A4 hoch/quer). Die Zellen werden im Raster zentriert auf
der Seite verteilt; Schnittmarken liegen außerhalb der Zellen an den Ecken. Fotos werden aus der Vorlage für 300 dpi
in genau der Zielgröße erzeugt (render.render, ADR-010) und als JPEG eingebettet.

Tabelle ``print_layouts`` (Standardlayouts werden angelegt, Default-Annahmen bis Q11).
Ein-/Ausgabe: ``build_pdf(items, layout, render_photo)`` -> PDF-Bytes. ``items``: Liste von Dicts mit name, unit,
external_id, group und portrait_id (oder None = kein Foto). ``render_photo(portrait_id, fmt, width_px)`` -> JPEG-Bytes.

KI-Offenlegung (SP-69/81, AI Act Art. 50): Eingebettete Fotos behalten ihre XMP-Kennzeichnung nicht verlässlich
(PDF-Leser zeigen sie nicht). Enthält eine Seite ein KI-bearbeitetes Foto, steht deshalb unten ein kleiner sichtbarer
Hinweis, und die PDF-Metadaten (Betreff/Stichwörter) nennen es.
"""
from __future__ import annotations

import io
import json
import sqlite3
import time
from collections.abc import Callable

from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from .pipeline.io import is_ai_marked

FIELDS = {"name": "Name", "unit": "Abteilung/Wohnbereich", "external_id": "Personal-/Bewohnernr.", "group": "Gruppe"}
GROUP_LABEL = {"mitarbeitende": "Mitarbeitende", "bewohnende": "Bewohnende"}
RATIO = {"4:5": 5 / 4, "1:1": 1.0, "2:3": 3 / 2}
DPI = 300
AI_NOTE = "Hinweis: Einzelne Fotos auf dieser Seite wurden mit generativer KI bearbeitet (z. B. Kleidung)."

SCHEMA = """
CREATE TABLE IF NOT EXISTS print_layouts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    cell_w REAL NOT NULL, cell_h REAL NOT NULL,      -- mm
    fmt TEXT NOT NULL DEFAULT '4:5',
    fields TEXT NOT NULL DEFAULT '["name"]',          -- JSON-Liste aus FIELDS
    font_size REAL NOT NULL DEFAULT 9,                -- pt, erste Zeile fett; wird bei Bedarf verkleinert
    margin REAL NOT NULL DEFAULT 10,                  -- mm Seitenrand
    gap REAL NOT NULL DEFAULT 4,                      -- mm zwischen Zellen (Platz für Schnittmarken)
    padding REAL NOT NULL DEFAULT 1.5,                -- mm Innenabstand der Zelle
    landscape INTEGER NOT NULL DEFAULT 0,
    crop_marks INTEGER NOT NULL DEFAULT 1,
    border INTEGER NOT NULL DEFAULT 0,                -- dünner Rahmen um die Zelle (z. B. für Türschilder)
    sort INTEGER NOT NULL DEFAULT 100,
    created REAL NOT NULL
);
"""
_COLS = ("id", "name", "cell_w", "cell_h", "fmt", "fields", "font_size", "margin", "gap", "padding", "landscape",
         "crop_marks", "border", "sort", "created")

DEFAULT_LAYOUTS = [
    {"name": "Medikamenten-Etikett 30×40 mm", "cell_w": 30, "cell_h": 40, "fmt": "1:1", "fields": ["name", "unit"],
     "font_size": 7, "gap": 4, "sort": 10},
    {"name": "Ausweis 54×86 mm", "cell_w": 54, "cell_h": 86, "fmt": "4:5", "fields": ["name", "unit", "external_id"],
     "font_size": 10, "gap": 6, "border": 1, "sort": 20},
    {"name": "Türschild 90×120 mm", "cell_w": 90, "cell_h": 120, "fmt": "4:5", "fields": ["name", "unit"],
     "font_size": 18, "gap": 6, "border": 1, "sort": 30},
]


def init(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)
    if con.execute("SELECT COUNT(*) FROM print_layouts").fetchone()[0] == 0:
        for lay in DEFAULT_LAYOUTS:
            create(con, lay)


def _row(r) -> dict:
    d = dict(zip(_COLS, r, strict=True))
    d["fields"] = json.loads(d["fields"])
    for k in ("landscape", "crop_marks", "border"):
        d[k] = bool(d[k])
    return d


def list_all(con: sqlite3.Connection) -> list[dict]:
    return [_row(r) for r in con.execute(f"SELECT {', '.join(_COLS)} FROM print_layouts ORDER BY sort, name")]


def get(con: sqlite3.Connection, lid: int) -> dict | None:
    r = con.execute(f"SELECT {', '.join(_COLS)} FROM print_layouts WHERE id = ?", (lid,)).fetchone()
    return _row(r) if r else None


def validate(d: dict) -> dict:
    v = {"name": " ".join(str(d.get("name", "")).split())[:60], "fmt": d.get("fmt", "4:5"),
         "cell_w": float(d.get("cell_w", 54)), "cell_h": float(d.get("cell_h", 86)),
         "fields": list(d.get("fields") or ["name"]), "font_size": float(d.get("font_size", 9)),
         "margin": float(d.get("margin", 10)), "gap": float(d.get("gap", 4)), "padding": float(d.get("padding", 1.5)),
         "landscape": bool(d.get("landscape", False)), "crop_marks": bool(d.get("crop_marks", True)),
         "border": bool(d.get("border", False)), "sort": int(d.get("sort", 100))}
    if not v["name"]:
        raise ValueError("Name fehlt")
    if v["fmt"] not in RATIO:
        raise ValueError(f"Bildformat muss eines von {tuple(RATIO)} sein")
    if any(f not in FIELDS for f in v["fields"]):
        raise ValueError(f"Textzeilen erlaubt: {', '.join(FIELDS)}")
    if not (10 <= v["cell_w"] <= 190 and 10 <= v["cell_h"] <= 277):
        raise ValueError("Zellgröße: Breite 10–190 mm, Höhe 10–277 mm")
    if not (4 <= v["font_size"] <= 48 and 0 <= v["margin"] <= 30 and 0 <= v["gap"] <= 30 and 0 <= v["padding"] <= 10):
        raise ValueError("Schrift 4–48 pt, Rand/Abstand 0–30 mm, Innenabstand 0–10 mm")
    page_w, page_h = _page(v["landscape"])
    if v["cell_w"] * mm > page_w - 2 * v["margin"] * mm or v["cell_h"] * mm > page_h - 2 * v["margin"] * mm:
        raise ValueError("Zelle passt nicht auf die Seite")
    if photo_box(v)[1] <= 3:
        raise ValueError("Zu wenig Platz für das Foto – Zelle höher oder weniger Textzeilen")
    return v


def create(con: sqlite3.Connection, d: dict) -> int:
    v = validate(d)
    with con:
        cur = con.execute(f"INSERT INTO print_layouts ({', '.join(_COLS[1:])}) VALUES ({', '.join('?' * (len(_COLS) - 1))})",
                          (v["name"], v["cell_w"], v["cell_h"], v["fmt"], json.dumps(v["fields"]), v["font_size"],
                           v["margin"], v["gap"], v["padding"], int(v["landscape"]), int(v["crop_marks"]),
                           int(v["border"]), v["sort"], time.time()))
    return int(cur.lastrowid)


def update(con: sqlite3.Connection, lid: int, d: dict) -> None:
    cur = get(con, lid)
    if cur is None:
        raise KeyError(lid)
    v = validate({**cur, **{k: val for k, val in d.items() if val is not None}})
    with con:
        con.execute("UPDATE print_layouts SET name=?, cell_w=?, cell_h=?, fmt=?, fields=?, font_size=?, margin=?, gap=?, "
                    "padding=?, landscape=?, crop_marks=?, border=?, sort=? WHERE id=?",
                    (v["name"], v["cell_w"], v["cell_h"], v["fmt"], json.dumps(v["fields"]), v["font_size"], v["margin"],
                     v["gap"], v["padding"], int(v["landscape"]), int(v["crop_marks"]), int(v["border"]), v["sort"], lid))


def delete(con: sqlite3.Connection, lid: int) -> None:
    with con:
        con.execute("DELETE FROM print_layouts WHERE id = ?", (lid,))


# --- Geometrie ---------------------------------------------------------------------------------
def _page(is_landscape: bool) -> tuple[float, float]:
    return landscape(A4) if is_landscape else A4


def _line_h(layout: dict) -> float:
    """Höhe einer Textzeile in mm (Schriftgröße pt -> mm, Zeilenabstand 1.25)."""
    return layout["font_size"] * 1.25 * 25.4 / 72


def photo_box(layout: dict) -> tuple[float, float]:
    """(Breite, Höhe) des Fotos in mm: so groß wie möglich bei festem Seitenverhältnis über den Textzeilen."""
    pad = layout["padding"]
    avail_w = layout["cell_w"] - 2 * pad
    avail_h = layout["cell_h"] - 2 * pad - len(layout["fields"]) * _line_h(layout) - (1 if layout["fields"] else 0)
    r = RATIO[layout["fmt"]]
    w = min(avail_w, avail_h / r)
    return w, w * r


def grid(layout: dict) -> tuple[int, int, float, float]:
    """(Spalten, Zeilen, x0, y0_oben) in Punkten – Raster zentriert innerhalb der Ränder."""
    pw, ph = _page(layout["landscape"])
    cw, ch, gap, m = layout["cell_w"] * mm, layout["cell_h"] * mm, layout["gap"] * mm, layout["margin"] * mm
    cols = max(1, int((pw - 2 * m + gap) // (cw + gap)))
    rows = max(1, int((ph - 2 * m + gap) // (ch + gap)))
    x0 = (pw - (cols * cw + (cols - 1) * gap)) / 2
    y_top = ph - (ph - (rows * ch + (rows - 1) * gap)) / 2
    return cols, rows, x0, y_top


def _crop_marks(c: canvas.Canvas, x: float, y: float, w: float, h: float, gap: float) -> None:
    """Kurze Linien außerhalb der Zellecken (Länge ≤ halber Abstand, damit sie Nachbarzellen nicht berühren)."""
    ln, off = min(3 * mm, max(gap / 2 - 0.3 * mm, 1.5 * mm)), 0.8 * mm
    c.setLineWidth(0.25)
    c.setStrokeGray(0.2)
    for cx, sx in ((x, -1), (x + w, 1)):
        for cy, sy in ((y, -1), (y + h, 1)):
            c.line(cx + sx * off, cy, cx + sx * (off + ln), cy)  # horizontal
            c.line(cx, cy + sy * off, cx, cy + sy * (off + ln))  # vertikal


def _fit_text(text: str, font: str, size: float, max_w: float) -> tuple[str, float]:
    """Schrift bis 75 % verkleinern (lesbar bleiben), danach mit … kürzen."""
    s = size
    while stringWidth(text, font, s) > max_w and s > size * 0.75:
        s -= 0.25
    while stringWidth(text, font, s) > max_w and len(text) > 1:
        text = text[:-2] + "…"
    return text, s


def build_pdf(items: list[dict], layout: dict, render_photo: Callable[[str, str, int], bytes],
              title: str = "Portraits", ai_note: bool = False) -> bytes:
    """PDF-Druckbogen. ``ai_note``: sichtbare Hinweiszeile auf Seiten mit KI-Fotos (Q21, Einstellung
    ``print_ai_note``); die Metadaten-Kennzeichnung des PDFs wird unabhängig davon immer gesetzt."""
    buf = io.BytesIO()
    pw, ph = _page(layout["landscape"])
    c = canvas.Canvas(buf, pagesize=(pw, ph), pageCompression=0, invariant=1)
    c.setTitle(title)
    c.setAuthor("Portrait Studio")
    cols, rows, x0, y_top = grid(layout)
    cw, ch, gap, pad = layout["cell_w"] * mm, layout["cell_h"] * mm, layout["gap"] * mm, layout["padding"] * mm
    fw, fh = (v * mm for v in photo_box(layout))
    px_w = max(32, round(photo_box(layout)[0] / 25.4 * DPI))
    per_page = cols * rows
    page_ai = any_ai = False   # Seite/Bogen enthält ein KI-bearbeitetes Foto (SP-69/81)

    def note() -> None:
        if page_ai and ai_note:
            c.setFillGray(0.35)
            c.setFont("Helvetica", 6)
            c.drawCentredString(pw / 2, 4 * mm, AI_NOTE)

    for i, it in enumerate(items):
        if i and i % per_page == 0:
            note()
            page_ai = False
            c.showPage()
        k = i % per_page
        x = x0 + (k % cols) * (cw + gap)
        y = y_top - (k // cols + 1) * ch - (k // cols) * gap  # untere linke Ecke der Zelle
        if layout["crop_marks"]:
            _crop_marks(c, x, y, cw, ch, gap)
        if layout["border"]:
            c.setLineWidth(0.4)
            c.setStrokeGray(0.75)
            c.rect(x, y, cw, ch)
        px, py = x + (cw - fw) / 2, y + ch - pad - fh
        if it.get("portrait_id"):
            data = render_photo(it["portrait_id"], layout["fmt"], px_w)
            if is_ai_marked(data):
                page_ai = any_ai = True
            c.drawImage(ImageReader(io.BytesIO(data)), px, py, fw, fh)
        else:
            c.setFillGray(0.92)
            c.rect(px, py, fw, fh, stroke=0, fill=1)
            c.setFillGray(0.5)
            c.setFont("Helvetica", max(5, layout["font_size"] * 0.8))
            c.drawCentredString(px + fw / 2, py + fh / 2, "kein Foto")
        # Textzeilen unter dem Foto, erste fett
        ty = py - 1 * mm
        for n, field in enumerate(layout["fields"]):
            raw = it.get(field) or ""
            if field == "group":
                raw = GROUP_LABEL.get(raw, raw)
            font = "Helvetica-Bold" if n == 0 else "Helvetica"
            text, size = _fit_text(str(raw), font, layout["font_size"] * (1 if n == 0 else 0.85), cw - 2 * pad)
            ty -= _line_h(layout) * mm
            c.setFillGray(0)
            c.setFont(font, size)
            c.drawCentredString(x + cw / 2, ty + 0.25 * _line_h(layout) * mm, text)
    if not items:
        c.setFont("Helvetica", 12)
        c.drawString(72, ph - 72, "Keine Einträge.")
    note()
    if any_ai:
        c.setSubject("Enthält mit generativer KI bearbeitete Fotos")
        c.setKeywords("KI-bearbeitet, compositeWithTrainedAlgorithmicMedia")
    c.showPage()
    c.save()
    return buf.getvalue()
