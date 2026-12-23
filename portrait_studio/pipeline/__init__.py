"""Pipeline-Orchestrierung: verbindet die Stufen zu ``process()``.

Reihenfolge (jede Stufe eigenes Modul, siehe Docstrings dort):
  io.load_image -> detect.detect_face -> segment.person_mask (auf Original, ADR-004)
  -> matting.refine_alpha -> align (Foto + Maske) -> matting.estimate_foreground (SP-07)
  -> normalize (WB, Belichtung, Kontrast) -> quality.check
  -> compose (Hintergrund) -> [optional enhance_openai auf dem fertigen Bild]
Ergebnis: ``PortraitResult`` mit Bildern + Metadaten (JSON-fähig).
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

import numpy as np

from ..config import Settings
from . import align, compose, detect, io, matting, normalize, quality, segment

log = logging.getLogger(__name__)


@dataclass
class PortraitResult:
    image: np.ndarray                 # finales Bild (RGB, oder RGBA bei transparent)
    cutout: np.ndarray                # RGBA, ausgerichtet + normalisiert, ohne Hintergrund
    meta: dict = field(default_factory=dict)


def process(data: bytes, cfg: Settings, background: str | None = None, enhance: bool = False,
            seg_fn=None, enhance_prompt: str | None = None, enhance_if=None) -> PortraitResult:
    """Ganze Pipeline für ein Foto.

    ``seg_fn`` erlaubt Tests, die schwere Freistellung durch eine Attrappe zu ersetzen.
    ``enhance_if(warnings) -> bool``: KI nur, wenn die lokale Prüfung das erlaubt (Einladungen: kein
    kostenpflichtiger OpenAI-Aufruf für Fotos, die ohnehin abgelehnt werden).
    """
    t0 = time.perf_counter()
    timings: dict[str, float] = {}

    def lap(name: str):
        nonlocal t0
        now = time.perf_counter()
        timings[name] = round(now - t0, 3)
        t0 = now

    W, H = cfg.output_width, cfg.output_height
    rgb = io.load_image(data, cfg.max_input_side, int(cfg.max_input_megapixels * 1e6)); lap("load")
    face = detect.detect_face(rgb, cfg.models_dir / cfg.yunet_model, cfg.face_score_threshold); lap("detect")
    # Speicherbremse: bei knappem RAM leichtes Modell statt Dienst-Absturz (segment.choose_model)
    seg_model = segment.choose_model(cfg.seg_model, cfg.heavy_min_free_mb)
    alpha_src = (seg_fn or segment.person_mask)(rgb, seg_model); lap("segment")
    if cfg.alpha_refine:  # SP-07: Kante an Bildkanten (Haare) ausrichten, auf Originalauflösung
        alpha_src = matting.refine_alpha(rgb, alpha_src, eps=cfg.alpha_refine_eps); lap("refine")

    m = align.similarity_matrix(face, W, H, cfg.eye_center_x, cfg.eye_center_y, cfg.eye_distance)
    aligned = align.warp(rgb, m, W, H, border_value=(0, 0, 0))
    alpha = align.warp(alpha_src, m, W, H, border_value=0)
    cover = align.coverage_mask(rgb.shape, m, W, H); lap("align")
    if cfg.fg_decontaminate:  # SP-07: alte Hintergrundfarbe aus halbtransparenten Kantenpixeln entfernen
        aligned = matting.estimate_foreground(aligned, alpha); lap("decontaminate")

    face_mask = normalize.face_ellipse_mask((H, W), (cfg.eye_center_x * W, cfg.eye_center_y * H),
                                            cfg.eye_distance * W)
    head_mask = normalize.head_exclusion_mask((H, W), (cfg.eye_center_x * W, cfg.eye_center_y * H),
                                              cfg.eye_distance * W)
    upscale = abs(float(np.hypot(m[0, 0], m[0, 1])))  # Skalierungsanteil der Ähnlichkeitsmatrix
    warnings, metrics = quality.check(rgb, face, alpha_src, upscale, cover, alpha, cfg)

    fg, wb_gains, wb_info = normalize.white_balance(aligned, alpha, cfg.white_balance_strength,
                                                 face_mask, head_mask)
    fg, gain = normalize.exposure(fg, rgb, cfg.exposure_white_target, cfg.exposure_white_quantile,
                                  cfg.exposure_gain_min,
                                  cfg.exposure_gain_max)
    fg = normalize.local_contrast(fg); lap("normalize")

    bg_name = background or cfg.default_background
    bg = compose.render_background(bg_name, W, H, cfg.backgrounds_dir)
    final = compose.composite(fg, alpha, bg); lap("compose")

    # Optionale OpenAI-Veredelung (Q4/SP-11) auf dem FERTIGEN Bild – siehe enhance_openai-Docstring
    enhanced = False
    ai_usage = None
    if enhance and enhance_if is not None and not enhance_if(warnings):
        enhance = False
    if enhance:
        from . import ai_provider
        if bg is None:
            warnings.append({"code": "enhance_unavailable",
                             "text": "KI-Veredelung ist für transparenten Hintergrund nicht verfügbar."})
        elif ai_provider.available(cfg):
            # Externer Dienst: jeder Fehler (Netz, Modellname, Kontingent, Inhaltsfilter) darf das
            # Portrait nicht verhindern -> unveredeltes Ergebnis + Hinweis statt HTTP 500.
            usage = {"model": ai_provider.model_name(cfg)}
            ai_usage = usage  # SP-33: Token-Zähler (auch bei Fehlern protokollieren)
            try:
                # SP-77: aktiver Anbieter (OpenAI oder lokale KI) mit gleicher Signatur
                final = ai_provider.enhance_fn(cfg)(final, cfg.openai_api_key, cfg.openai_image_model, enhance_prompt,
                                                    usage_out=usage)
                enhanced = True
                usage["ok"] = True
            except Exception as exc:  # noqa: BLE001 – bewusst breit, siehe oben
                usage.update(ok=False, error=str(exc)[:300])
                log.warning("KI-Veredelung fehlgeschlagen (%s): %s", ai_provider.model_name(cfg), exc)
                warnings.append({"code": "enhance_failed",
                                 "text": "KI-Veredelung fehlgeschlagen – Portrait ohne Veredelung erstellt."})
            lap("enhance_openai")
        else:
            warnings.append({"code": "enhance_unavailable", "text": ai_provider.unavailable_reason(cfg)})

    meta = {
        "face": face.to_dict(), "background": bg_name, "size": [W, H],
        "white_balance_gains": wb_gains, "white_balance": wb_info, "exposure_gain": gain, "ai_enhanced": enhanced,
        "ai_usage": ai_usage,
        "warnings": warnings, "metrics": metrics, "timings_s": timings,
        "seg_model": seg_model, "seg_fallback": seg_model != cfg.seg_model,
    }
    return PortraitResult(image=final, cutout=np.dstack([fg, alpha]), meta=meta)
