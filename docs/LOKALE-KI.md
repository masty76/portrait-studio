# Lokale Bild-KI (ComfyUI) – Einrichtung (SP-77, vorbereitet)

Portrait Studio kann die KI-Veredelung und die Kleidungs-Version statt bei OpenAI auf einem **eigenen Rechner im
lokalen Netz** rechnen lassen. Unterstützt sind **Qwen-Image-Edit (2509)** und **FLUX.1 Kontext [dev]** über einen
**ComfyUI**-Server. Aktiv ist weiterhin **OpenAI** – umgeschaltet wird erst in *Einstellungen → KI → Anbieter*.

## Warum ein eigener Rechner?
Beide Modelle brauchen eine Grafikkarte mit **mind. 16 GB VRAM (fp8), besser 24 GB**. Der Portrait-Studio-Container
(z. B. ein Container mit 8 GB RAM, ohne dedizierte GPU) kann sie nicht ausführen. Der GPU-Rechner muss nur vom Portrait-Studio-Server per HTTP
erreichbar sein (Standard-Port 8188) – **nicht** aus dem Internet.

## 1. ComfyUI installieren (GPU-Rechner)
- ComfyUI (aktuelle Version, mit Qwen-Image-Edit-Plus- und Flux-Kontext-Knoten) installieren und mit
  `--listen 0.0.0.0 --port 8188` starten. Zugriff per Firewall auf die IP des Portrait-Studio-Servers beschränken.
- Ergebnisse/Uploads liegen in `ComfyUI/input` und `ComfyUI/output` (Dateinamen `ps-…`). Das sind **Personenfotos** –
  regelmäßig löschen (z. B. täglicher Cronjob `find input output -name 'ps-*' -mtime +1 -delete`).

## 2. Modelldateien (Namen wie in den mitgelieferten Workflows)
| Workflow | Ordner | Datei |
|---|---|---|
| Qwen | `models/diffusion_models` | `qwen_image_edit_2509_fp8_e4m3fn.safetensors` |
| Qwen | `models/text_encoders` | `qwen_2.5_vl_7b_fp8_scaled.safetensors` |
| Qwen | `models/vae` | `qwen_image_vae.safetensors` |
| FLUX | `models/diffusion_models` | `flux1-dev-kontext_fp8_scaled.safetensors` |
| FLUX | `models/text_encoders` | `clip_l.safetensors`, `t5xxl_fp8_e4m3fn_scaled.safetensors` |
| FLUX | `models/vae` | `ae.safetensors` |

**Lizenzen:** Qwen-Image-Edit: Apache 2.0. FLUX.1 Kontext [dev]: *FLUX.1 [dev] Non-Commercial License* – für den
geschäftlichen Einsatz ist eine kommerzielle Lizenz von Black Forest Labs nötig (vor Produktivbetrieb klären, Q20).

## 3. In Portrait Studio verbinden
*Einstellungen → KI → „Lokale KI (ComfyUI …) – vorbereitet“*: Adresse eintragen (z. B. `http://192.0.2.50:8188`),
speichern, **„Qwen testen“ / „FLUX testen“** – prüft Verbindung, Grafikkarte und ob alle Modelldateien da sind
(ohne ein Bild zu rechnen). Erst danach oben den Anbieter umstellen. Zurück auf OpenAI geht jederzeit.

## Eigene Workflows
In ComfyUI anpassen (Schritte, Sampler, LoRA …), mit **„Export (API)“** speichern und in das Feld des Modells
kopieren. Platzhalter als ganze Werte: `{{INPUT_IMAGE}}` (Portrait), `{{PROMPT}}`, `{{SEED}}`, optional
`{{REF_IMAGE_1}}`–`{{REF_IMAGE_3}}` (Kleidungs-Vorgabebilder; fehlen sie, wird das Portrait eingesetzt).
Der Workflow muss genau ein Bild mit `SaveImage` ausgeben.

**Beliebiges Modell (ab 1.32):** Für andere Edit-Modelle oder neuere Versionen den Export in das Feld
*„Eigener Workflow“* kopieren, *„Eigenen Workflow testen“* und dann den Anbieter *„Lokal: eigener ComfyUI-Workflow“*
wählen. Die Lizenz der darin verwendeten Modelle prüfen Sie selbst; vor dem Umschalten einige Testfotos vergleichen
(Identität und Hautton müssen unverändert bleiben).

## Lizenzen
- **Qwen-Image-Edit**: Apache-2.0 – auch kommerziell nutzbar.
- **FLUX.1 Kontext [dev]**: FLUX.1 [dev] Non-Commercial License – nur nicht-kommerzielle Nutzung. Ob die Nutzung
  Ihrer Organisation (z. B. intern bei einer NPO) darunter fällt, prüfen Sie anhand des Lizenztexts; die App zeigt den
  Hinweis beim Anbieter an, entscheidet aber nicht.

## Was gleich bleibt
Prompts je Gruppe, Kleidungsvorgabe (Text oder Vorgabebild, Gesicht der Vorlage abgeschnitten), Kennzeichnung als
KI-Bild (XMP), Zählung im KI-Verbrauch (lokal ohne Tokens, Modell „lokal:…“), keine Namen an die KI (ADR-014).
