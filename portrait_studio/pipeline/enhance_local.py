"""SP-77 (vorbereitet): Lokale Bild-KI über einen ComfyUI-Server – Qwen-Image-Edit oder FLUX.1 Kontext.

Warum ComfyUI: Qwen-Image-Edit (2509) und FLUX.1 Kontext [dev] laufen dort nativ, inkl. mehrerer Referenzbilder
(Kleidungs-Vorgabebilder, SP-76). Andere Oberflächen (AUTOMATIC1111/Forge) können diese Edit-Modelle nicht
zuverlässig. Die Modelle brauchen eine GPU mit ≥ 16–24 GB VRAM – sie laufen NICHT im Portrait-Studio-Container
(8 GB RAM, keine dGPU), sondern auf einem eigenen Rechner im lokalen Netz. Vorteil: Fotos verlassen das Netz nicht.

Ablauf (ComfyUI-HTTP-API):
1. Bild(er) hochladen: ``POST /upload/image`` (multipart, neutrale Dateinamen ``ps-<zufall>-portrait.png``)
2. Workflow (API-Format-JSON) mit Platzhaltern füllen und ``POST /prompt`` -> prompt_id
3. ``GET /history/{prompt_id}`` abfragen, bis fertig; erstes Ausgabebild über ``GET /view`` holen
4. Ergebnis auf Eingabegröße skalieren (Edit-Modelle arbeiten intern ~1 MP)

Platzhalter im Workflow (als ganze String-Werte): ``{{INPUT_IMAGE}}`` (Portrait), ``{{REF_IMAGE_1..3}}``
(Vorgabebilder; fehlende werden mit dem Portrait belegt, damit ein Workflow für beide Fälle reicht),
``{{PROMPT}}``, ``{{SEED}}`` (Zahl). Mitgelieferte Vorlagen in ``portrait_studio/workflows/``; eigene Exporte
(„Save (API Format)“) können in den Einstellungen hinterlegt werden.

Datenschutz wie bei OpenAI (ADR-014): nur Bildpunkte (PNG ohne Metadaten) und der Prompt – keine Namen.
Ein-/Ausgabe: ``enhance(rgb, base_url, workflow, prompt, refs, usage_out)`` -> RGB gleicher Größe; wirft bei Fehlern.
``check(base_url, workflow)`` -> Erreichbarkeit, GPU, fehlende Modelldateien (für „Verbindung testen“).
"""
from __future__ import annotations

import io
import json
import random
import time
import uuid
from pathlib import Path

import httpx
import numpy as np
from PIL import Image

WORKFLOW_DIR = Path(__file__).resolve().parent.parent / "workflows"
# Anbieter-Schlüssel (appsettings.PROVIDERS) -> mitgelieferte Workflow-Vorlage
TEMPLATES = {"comfyui-qwen": "qwen_image_edit.json", "comfyui-flux": "flux_kontext.json"}
REF_SLOTS = 3
# Loader-Knoten -> (Eingabefeld, ComfyUI-Modellordner) für die Prüfung „Modelldateien vorhanden?“
LOADERS = {
    "UNETLoader": (("unet_name", "diffusion_models"),),
    "CLIPLoader": (("clip_name", "text_encoders"),),
    "DualCLIPLoader": (("clip_name1", "text_encoders"), ("clip_name2", "text_encoders")),
    "VAELoader": (("vae_name", "vae"),),
    "LoraLoaderModelOnly": (("lora_name", "loras"),),
}


class LocalAIError(RuntimeError):
    """Fehler des lokalen KI-Servers (Text für Oberfläche/ai_usage)."""


def default_workflow(provider: str) -> str:
    """Mitgelieferte Workflow-Vorlage (JSON-Text) zum Anbieter."""
    return (WORKFLOW_DIR / TEMPLATES[provider]).read_text(encoding="utf-8")


def parse_workflow(text: str) -> dict:
    """Workflow-JSON prüfen: API-Format (Knoten-ID -> {class_type, inputs}) mit {{INPUT_IMAGE}} und {{PROMPT}}."""
    try:
        wf = json.loads(text)
    except json.JSONDecodeError as exc:
        raise LocalAIError(f"Workflow ist kein gültiges JSON: {exc}") from exc
    if not isinstance(wf, dict) or not wf or not all(isinstance(n, dict) and "class_type" in n for n in wf.values()):
        raise LocalAIError("Workflow bitte im ComfyUI-API-Format exportieren („Save (API Format)“).")
    for ph in ("{{INPUT_IMAGE}}", "{{PROMPT}}"):
        if ph not in text:
            raise LocalAIError(f"Platzhalter {ph} fehlt im Workflow.")
    return wf


def fill(wf: dict, values: dict) -> dict:
    """Platzhalter (ganze String-Werte) rekursiv ersetzen; Original bleibt unverändert."""
    def walk(v):
        if isinstance(v, dict):
            return {k: walk(x) for k, x in v.items()}
        if isinstance(v, list):
            return [walk(x) for x in v]
        if isinstance(v, str) and v in values:
            return values[v]
        return v
    return walk(wf)


def _png(rgb: np.ndarray) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(rgb)).save(buf, format="PNG")
    return buf.getvalue()


def _upload(client: httpx.Client, data: bytes, name: str) -> str:
    r = client.post("/upload/image", files={"image": (name, data, "image/png")}, data={"overwrite": "true"})
    if r.status_code != 200:
        raise LocalAIError(f"Upload zum lokalen KI-Server fehlgeschlagen ({r.status_code}).")
    j = r.json()
    return f"{j['subfolder']}/{j['name']}" if j.get("subfolder") else j["name"]


def _first_image(outputs: dict) -> dict:
    for node in outputs.values():
        for img in node.get("images") or []:
            if img.get("type") == "output":
                return img
    for node in outputs.values():
        for img in node.get("images") or []:
            return img
    raise LocalAIError("Der Workflow hat kein Bild ausgegeben (SaveImage-Knoten fehlt?).")


def enhance(rgb: np.ndarray, base_url: str, workflow: str, prompt: str, refs: list[bytes] | None = None,
            usage_out: dict | None = None, timeout: float = 600.0, poll: float = 1.0,
            transport: httpx.BaseTransport | None = None) -> np.ndarray:
    """Portrait (RGB) mit dem lokalen Workflow bearbeiten; Rückgabe RGB in Eingabegröße.
    transport: nur für Tests (httpx.MockTransport)."""
    wf = parse_workflow(workflow)
    tag = uuid.uuid4().hex[:12]
    started = time.monotonic()
    with httpx.Client(base_url=base_url.rstrip("/"), timeout=60, transport=transport) as client:
        try:
            inp = _upload(client, _png(rgb), f"ps-{tag}-portrait.png")
            ref_names = [_upload(client, data, f"ps-{tag}-kleidung-{i}.png")
                         for i, data in enumerate((refs or [])[:REF_SLOTS], 1)]
        except httpx.HTTPError as exc:
            raise LocalAIError(f"Lokaler KI-Server nicht erreichbar: {exc}") from exc
        values = {"{{INPUT_IMAGE}}": inp, "{{PROMPT}}": prompt, "{{SEED}}": random.randint(1, 2**31 - 1)}
        for i in range(REF_SLOTS):
            values[f"{{{{REF_IMAGE_{i + 1}}}}}"] = ref_names[i] if i < len(ref_names) else inp
        r = client.post("/prompt", json={"prompt": fill(wf, values), "client_id": "portrait-studio"})
        if r.status_code != 200:
            detail = r.json().get("error", {}).get("message", "") if "json" in r.headers.get("content-type", "") else ""
            raise LocalAIError(f"Workflow abgelehnt ({r.status_code}) {detail}".strip())
        pid = r.json()["prompt_id"]
        while True:
            h = client.get(f"/history/{pid}").json().get(pid)
            if h:
                status = h.get("status") or {}
                if status.get("status_str") == "error":
                    raise LocalAIError("Lokale KI meldet einen Fehler beim Ausführen des Workflows.")
                if h.get("outputs") and status.get("completed", True):
                    break
            if time.monotonic() - started > timeout:
                raise LocalAIError(f"Lokale KI hat nach {int(timeout)} s kein Ergebnis geliefert.")
            time.sleep(poll)
        img = _first_image(h["outputs"])
        r = client.get("/view", params={"filename": img["filename"], "subfolder": img.get("subfolder", ""),
                                        "type": img.get("type", "output")})
        if r.status_code != 200:
            raise LocalAIError(f"Ergebnisbild nicht abrufbar ({r.status_code}).")
    out = Image.open(io.BytesIO(r.content)).convert("RGB")
    h, w = rgb.shape[:2]
    if out.size != (w, h):
        out = out.resize((w, h), Image.Resampling.LANCZOS)
    if usage_out is not None:
        usage_out.update(input_tokens=0, output_tokens=0, total_tokens=0,
                         seconds=round(time.monotonic() - started, 1))
    return np.asarray(out)


def check(base_url: str, workflow: str, transport: httpx.BaseTransport | None = None) -> dict:
    """Erreichbarkeit + GPU + fehlende Modelldateien des Workflows. Wirft LocalAIError bei Fehlern."""
    wf = parse_workflow(workflow)
    try:
        with httpx.Client(base_url=base_url.rstrip("/"), timeout=10, transport=transport) as client:
            stats = client.get("/system_stats").json()
            folders: dict[str, list[str]] = {}
            missing = []
            for node in wf.values():
                for field, folder in LOADERS.get(node["class_type"], ()):
                    name = node.get("inputs", {}).get(field)
                    if not isinstance(name, str):
                        continue
                    if folder not in folders:
                        r = client.get(f"/models/{folder}")
                        folders[folder] = r.json() if r.status_code == 200 else []
                    if name not in folders[folder]:
                        missing.append(f"{folder}/{name}")
    except (httpx.HTTPError, ValueError) as exc:
        raise LocalAIError(f"Lokaler KI-Server nicht erreichbar: {exc}") from exc
    devices = [{"name": d.get("name", ""), "vram_gb": round((d.get("vram_total") or 0) / 2**30, 1)}
               for d in stats.get("devices", [])]
    return {"ok": not missing, "version": (stats.get("system") or {}).get("comfyui_version", ""),
            "devices": devices, "missing": sorted(set(missing))}
