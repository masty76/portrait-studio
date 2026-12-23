"""SP-05b: Qualitätsprüfung – liefert Warnungen, die dem Nutzer angezeigt werden.

Jede Prüfung gibt einen Eintrag {"code", "text", "tip"} zurück. ``code`` ist stabil (für API/Tests),
``text`` sagt, was nicht passt, ``tip`` wie man es beim nächsten Foto besser macht (SP-21). Neue Prüfungen hier
ergänzen (inkl. TIPS) und in tests/ abdecken. Welche Befunde eine Abgabe blockieren, steht in invites.BLOCKING
bzw. in den Admin-Einstellungen (``q_blocking``); Schwellen sind dort ebenfalls einstellbar (SP-21).

Wichtig: Prüfungen beziehen sich auf das *Originalfoto* (Pixel der Person), nicht auf den
Zielrahmen – sonst würde z. B. ein niedrig aufgelöstes, hochskaliertes Foto als "unscharf"
gelten, oder leerer Rand oberhalb des Fotos als "Kopf abgeschnitten" (der wird ja durch den
Hintergrund ersetzt und ist kein Problem).
"""
from __future__ import annotations

import cv2
import numpy as np

from . import eyes
from .detect import Face
from .normalize import face_ellipse_mask, highlight_level

# Sharpness wird auf einem Gesichtsausschnitt mit diesem normierten Augenabstand gemessen,
# damit der Wert unabhängig von Auflösung und Abstand vergleichbar ist.
NORM_EYE_DIST = 60

# SP-21: konkrete Tipps je Befund (für die fotografierte Person, Du-Form wie die Einladungsseite)
TIPS: dict[str, str] = {
    "multiple_faces": "Allein ins Bild stellen; andere Personen/Fotos im Hintergrund vermeiden.",
    "low_resolution": "Näher herangehen (Kopf bis Brust füllt das Bild) und die Hauptkamera statt Zoom verwenden.",
    "head_tilted": "Kopf gerade halten, Handy senkrecht und auf Augenhöhe.",
    "head_turned": "Schultern und Gesicht zur Kamera drehen und direkt in die Linse schauen.",
    "head_pitched": "Kinn gerade halten (weder heben noch senken), Handy auf Augenhöhe statt von oben/unten.",
    "blurry": "Handy ruhig halten, kurz auf das Gesicht tippen (scharf stellen), Linse abwischen.",
    "too_dark": "Mehr Licht: Gesicht zum Fenster drehen oder Raumlicht einschalten.",
    "too_bright": "Direkte Sonne und Blitz vermeiden – Schatten oder Fensterlicht ist besser.",
    "backlit": "Nicht mit dem Rücken zum Fenster/zur Sonne stehen – das Licht soll von vorne kommen.",
    "head_cropped": "Etwas mehr Abstand oder Handy etwas höher halten, damit über dem Kopf Platz bleibt.",
    "shoulders_cropped": "Etwas weiter weg gehen, damit Schultern und Brust ganz im Bild sind.",
    "eyes_closed": "Augen offen lassen und beim Auslösen in die Linse schauen; blendet das Licht, zur Seite drehen.",
}
# SP-85: Reihenfolge, in der Befunde der fotografierten Person genannt werden – „das Wichtigste zuerst“.
# Erst wer/wo (eine Person, Abstand, Bildausschnitt), dann Licht (schlechtes Licht verfälscht Schärfe- und
# Augenmessung), dann Kopfhaltung, zuletzt Schärfe/Augen. Wer die erste Ursache behebt, behebt oft die folgenden mit.
# Unbekannte Codes (z. B. enhance_*) kommen ans Ende, Reihenfolge untereinander bleibt erhalten.
PRIORITY: tuple[str, ...] = (
    "multiple_faces", "low_resolution", "head_cropped", "shoulders_cropped",
    "backlit", "too_dark", "too_bright",
    "head_turned", "head_pitched", "head_tilted",
    "blurry", "eyes_closed",
)


def rank(warnings: list[dict]) -> list[dict]:
    """Befunde nach PRIORITY sortieren (stabil). Das erste Element ist die Hauptursache (SP-85)."""
    order = {c: i for i, c in enumerate(PRIORITY)}
    return sorted(warnings, key=lambda w: order.get(w.get("code", ""), len(order)))


# Gegenlicht (SP-21, aus SP-08): Gesicht ohne eigene Lichter, während die Szene überstrahlt ist.
# Gemessen an den hellsten Stellen IM Gesicht (Glanzlichter auf Stirn/Nase gibt es bei Licht von vorne für jede
# Hautfarbe; Korpus: normal beleuchtet p99 ≥ 0.75 auch bei dunkler Haut, Gegenlicht 0.58) -> nicht hautton-abhängig.
BACKLIT_FACE_P99 = 0.65
BACKLIT_SCENE = 0.95


def face_highlight(rgb: np.ndarray, face: Face, q: float = 0.99) -> float:
    """Quantil q der L*-Helligkeit (0..1) im inneren Gesichtsoval."""
    mask = face_ellipse_mask(rgb.shape[:2], tuple(face.eye_center), face.eye_distance) > 0
    if not mask.any():
        return 1.0
    L = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)[..., 0][mask]
    return float(np.quantile(L, q)) / 255


def face_sharpness(rgb: np.ndarray, face: Face) -> float:
    """Laplace-Varianz im Gesichtsausschnitt, normiert auf NORM_EYE_DIST (nur verkleinern)."""
    x, y, w, h = (int(v) for v in face.box)
    x0, y0 = max(x, 0), max(y, 0)
    crop = rgb[y0:y + h, x0:x + w]
    if crop.size == 0:
        return 0.0
    s = min(1.0, NORM_EYE_DIST / max(face.eye_distance, 1))
    if s < 1:
        crop = cv2.resize(crop, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def check(original: np.ndarray, face: Face, alpha_src: np.ndarray, upscale: float,
          coverage: np.ndarray, alpha: np.ndarray, cfg) -> tuple[list[dict], dict]:
    """Gibt (Warnungen, Messwerte) zurück.

    original/alpha_src: Foto + Personenmaske im Originalraster
    upscale: Vergrößerungsfaktor Original -> Zielrahmen (aus der Ausrichtung)
    coverage/alpha: Abdeckungsmaske und Personenmaske im Zielrahmen
    """
    warnings: list[dict] = []

    def warn(code: str, text: str):
        warnings.append({"code": code, "text": text, "tip": TIPS.get(code, "")})

    if face.n_faces > 1:
        warn("multiple_faces", f"{face.n_faces} Gesichter erkannt – das größte wurde verwendet.")
    if upscale > cfg.max_upscale:
        warn("low_resolution", "Gesicht ist im Foto sehr klein/niedrig aufgelöst – bitte näher an die Kamera "
                               "oder höhere Auflösung verwenden.")
    if abs(face.roll_deg) > cfg.max_roll_deg:
        warn("head_tilted", "Kopf ist stark geneigt – bitte gerade halten.")
    if abs(face.yaw_ratio) > cfg.max_yaw_ratio:
        warn("head_turned", "Kopf ist zur Seite gedreht – bitte direkt in die Kamera schauen.")
    elif not cfg.pitch_min <= face.pitch_ratio <= cfg.pitch_max:  # bei Profil ist die Nicken-Schätzung unsinnig
        warn("head_pitched", "Kopf ist nach oben oder unten geneigt – bitte geradeaus in die Kamera schauen.")

    # SP-53: Augen geschlossen? ADNet-Landmarken + OFIQ-EyesOpen (Geometrie, hautton-neutral). Bei Profil
    # (head_turned) unsinnig -> nicht messen. Fehlt das Modell, bleibt der Wert None (Prüfung übersprungen).
    eyes_val = None
    if abs(face.yaw_ratio) <= cfg.max_yaw_ratio:
        eyes_val = eyes.eyes_open(original, face, cfg.models_dir / cfg.adnet_model)
        if eyes_val is not None and eyes_val < cfg.eyes_open_min:
            warn("eyes_closed", "Augen wirken geschlossen – bitte mit offenen Augen in die Kamera schauen.")

    sharp = face_sharpness(original, face)
    if sharp < cfg.blur_threshold:
        warn("blurry", "Bild wirkt unscharf – Kamera ruhig halten / Linse reinigen.")

    # Helligkeit des Gesichts im Original (vor Korrektur)
    x, y, w, h = (int(v) for v in face.box)
    face_px = original[max(y, 0):y + h, max(x, 0):x + w]
    luma = float(cv2.cvtColor(face_px, cv2.COLOR_RGB2GRAY).mean()) / 255 if face_px.size else 0.5
    # Fairness (ADR-016): Gesichtshelligkeit allein verwechselt dunkle Haut mit Unterbelichtung.
    # Daher "zu dunkel" nur, wenn das Gesicht extrem dunkel ist ODER dunkel UND das ganze Foto
    # keine hellen Bereiche hat (= wirklich unterbelichtet). Gegenlicht bei heller Szene meldet
    # diese Prüfung bewusst nicht – lieber ein schwaches Foto zulassen als dunkle Haut abweisen.
    scene_hi = highlight_level(original, cfg.exposure_white_quantile)
    if luma < 0.10 or (luma < 0.22 and scene_hi < 0.60):
        warn("too_dark", "Gesicht ist sehr dunkel – bitte zum Licht drehen.")
    elif luma > 0.88:
        warn("too_bright", "Gesicht ist überbelichtet – direkte Sonne/Blitz vermeiden.")
    face_hi = face_highlight(original, face)
    if face_hi < BACKLIT_FACE_P99 and scene_hi > BACKLIT_SCENE:
        warn("backlit", "Gegenlicht: das Gesicht liegt im Schatten, der Hintergrund ist sehr hell.")

    # Kopf angeschnitten = Person berührt den *oberen Fotorand* (Haare/Kopf fehlen wirklich)
    top_rows = alpha_src[:3]
    if (top_rows > 128).mean() > 0.02:
        warn("head_cropped", "Kopf berührt den oberen Bildrand – etwas mehr Abstand / Kamera höher.")

    # Körper endet sichtbar über dem unteren Rahmenrand: im Zielrahmen unten gibt es Bereiche
    # außerhalb des Fotos, während die Person bis zur Fotokante reicht -> harte Schnittkante.
    H = alpha.shape[0]
    rows_with_person = np.where((alpha > 128).any(axis=1))[0]
    if rows_with_person.size and rows_with_person.max() < H * 0.97 and (alpha_src[-3:] > 128).any():
        warn("shoulders_cropped", "Schultern fehlen im Bild – Kamera etwas weiter weg halten.")
    return warnings, {"sharpness": round(sharp, 1), "face_luma_before": round(luma, 3),
                      "scene_highlight": round(scene_hi, 3), "face_highlight": round(face_hi, 3),
                      "upscale": round(upscale, 2), "eyes_open": eyes_val}
