"""Zentrale Konfiguration von Portrait Studio.

Alle Werte können per Umgebungsvariable mit Präfix ``PS_`` überschrieben werden
(z. B. ``PS_OUTPUT_WIDTH=800``) oder über die Datei ``.env`` im Projektverzeichnis.
Neue Parameter bitte hier ergänzen *und* kurz dokumentieren, damit Pipeline-Stufen
keine "magischen Zahlen" enthalten.
"""
from __future__ import annotations

from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PS_", env_file=PROJECT_DIR / ".env", extra="ignore")

    # --- Speicherorte -------------------------------------------------------
    data_dir: Path = PROJECT_DIR / "data"            # Jobs (Uploads + Ergebnisse)
    models_dir: Path = PROJECT_DIR / "models"        # lokale ONNX-Modelle (YuNet)
    # Bild-Hintergründe (*.jpg/*.png): von Admins hochgeladen (SP-31) -> Nutzdaten, nicht im Repo
    backgrounds_dir: Path = PROJECT_DIR / "data" / "backgrounds"

    # --- Eingabe ------------------------------------------------------------
    max_input_side: int = 2048        # größere Handyfotos werden vorher verkleinert (Tempo, RAM)
    max_upload_mb: int = 25
    # SP-95: Bilder mit mehr Bildpunkten werden abgelehnt („Pixelbombe“: kleine Datei, riesiges Bild -> GBs RAM).
    # 64 MP deckt 48-MP-Handyfotos ab; 200-MP-Modi bitte auf normale Auflösung stellen.
    max_input_megapixels: float = 64.0

    # --- Zielrahmen (Master-Ausgabe) -----------------------------------------
    output_width: int = 1024
    output_height: int = 1280         # 4:5
    # Position der Augenmitte relativ zum Rahmen und Augenabstand relativ zur Breite.
    # 0.40/0.16 ergibt ein klassisches Kopf-Schulter-Portrait (0.20 = enger Headshot).
    eye_center_x: float = 0.50
    eye_center_y: float = 0.40
    eye_distance: float = 0.16

    # --- Gesichtserkennung ----------------------------------------------------
    face_score_threshold: float = 0.80
    yunet_model: str = "face_detection_yunet_2023mar.onnx"

    # --- Freistellung ---------------------------------------------------------
    seg_model: str = "birefnet-general-lite"  # SP-08/ADR-017: beste Kanten im Korpus, ~6 s; Alternative isnet-general-use (~1 s)
    # ADR-029: Freistellung der KI-Versionen (Hintergrund tauschen) mit dem LEICHTEN Modell: KI-Bilder haben einen
    # ruhigen Hintergrund; BiRefNet (~6.7 GB) im Hintergrund-Thread hat den Dienst am 2026-12-14 in OOM getrieben.
    cutout_seg_model: str = "isnet-general-use"
    # Speicherbremse (v1.5.1): schweres Modell (BiRefNet) nur, wenn so viel RAM frei ist; sonst isnet.
    # SP-90 (2026-12-22): 6500 reichte nicht – BiRefNet-lite braucht allein > 5.8 GB (Messung im Kindprozess mit
    # Wächter abgebrochen; 2026-12-09: 6.7 GB), Eingang fest 1024², ORT-Optimierungsstufe ändert nichts. Mit dem
    # Dienst (~1 GB) ergibt das ~7.8 GB -> OOM-Kill bei 8 GB (2026-12-21). Bei 7500 lief direkt nach einem Neustart
    # (7.5 GB frei) BiRefNet (Spitze 6.5 GB), danach nur noch isnet -> uneinheitliche Haarkanten. 8000 heißt:
    # bei 8 GB RAM immer isnet (einheitlich), BiRefNet erst ab ~10 GB Container-RAM (Q22).
    heavy_min_free_mb: int = 8000
    # SP-07: Guided-Filter-Kantenverfeinerung. Default aus: auf dem Testbild (512 px) breitere Kante +
    # Löcher in blonden Glanzlichtern, kein Saum-Gewinn. Neu bewerten mit SP-08-Korpus (hochauflösend).
    alpha_refine: bool = False
    alpha_refine_eps: float = 1e-2    # Glättung des Guided Filters; klein = folgt Bildkanten stärker
    fg_decontaminate: bool = True     # SP-07: Farbsaum entfernen (matting.estimate_foreground)

    # --- Normalisierung (ADR-003: begrenzt, Hautton bleibt) -----------------------
    # Belichtung nach den Lichtern des ganzen Fotos, nicht nach dem Gesicht (ADR-016, Hautton-Fairness)
    exposure_white_target: float = 0.95   # Ziel-Helligkeit (0..1) der Lichter
    exposure_white_quantile: float = 0.98 # welches Helligkeits-Quantil als "Lichter" gilt
    exposure_gain_min: float = 0.75
    exposure_gain_max: float = 1.35
    white_balance_strength: float = 0.6  # 0 = aus, 1 = voller Gray-World-Abgleich

    # --- Qualitätsprüfung -------------------------------------------------------
    max_upscale: float = 3.0          # Original muss höchstens so stark vergrößert werden, sonst "low_resolution"
    blur_threshold: float = 60.0      # Laplace-Varianz im Gesicht (normiert auf 60 px Augenabstand)
    max_roll_deg: float = 25.0        # stärkere Kopfneigung -> Warnung
    max_yaw_ratio: float = 0.40       # Kopfdrehung (Nase/Augenabstand) -> "head_turned" (SP-08)
    pitch_min: float = 0.40           # Kopf im Nacken (Nase nahe Augenlinie) -> "head_pitched" (SP-15, Hinweis)
    # SP-53: EyesOpen (OFIQ, 0..100) unter diesem Wert -> Hinweis "eyes_closed". Kalibriert 2026-12-22
    # (docs/tasks/SP-53-augen-geschlossen.md): geschlossene Augen (18 Commons-Fotos, alle Hauttöne) <= 60, offene
    # (Korpus 21 + 15 Lachen) >= 68. Die OFIQ-Mitte 50 hätte 6 von 18 geschlossenen Augen übersehen.
    eyes_open_min: float = 64.0
    adnet_model: str = "ADNet.onnx"   # 98 Landmarken (OFIQ-Modellpaket, MIT), scripts/fetch-models.sh
    pitch_max: float = 0.75           # Kinn gesenkt -> "head_pitched"; Korpus frontal 0.52–0.63

    # --- Standard-Hintergrund ---------------------------------------------------
    default_background: str = "studio-grey"

    # --- OpenAI (optional, ADR-001) ----------------------------------------------
    # Hauptschalter (Q4): nur wenn True UND Key vorhanden, bietet die UI die Veredelung an. Fotos gehen
    # dann an OpenAI -> pro Foto zusätzlich Opt-in der Person (Häkchen, Default aus).
    openai_enabled: bool = False
    # Key aus .env: PS_OPENAI_API_KEY oder OPENAI_API_KEY (Standardname des OpenAI-SDK). Nie ins Repo!
    openai_api_key: str | None = Field(default=None, validation_alias=AliasChoices("PS_OPENAI_API_KEY", "OPENAI_API_KEY"))
    # gpt-image-1 ist für den Key nicht (mehr) verfügbar (400 "does not exist", 2026-11-10)
    openai_image_model: str = "gpt-image-2"
    # SP-77 (vorbereitet): lokale Bild-KI über ComfyUI. Aktiv nur, wenn in den Einstellungen als Anbieter gewählt.
    ai_provider: str = "openai"
    local_ai_url: str = ""            # z. B. http://192.0.2.50:8188 (eigener GPU-Rechner, nicht dieser Container)
    local_ai_workflow: str = ""       # leer = mitgelieferte Vorlage (portrait_studio/workflows/)
    local_ai_timeout: int = 600       # Sekunden je Bild (lokale GPU kann deutlich langsamer sein als OpenAI)
    # SP-105: weiterer Cloud-Dienst mit OpenAI-kompatibler Bild-Schnittstelle (images/edits), eigene Adresse + Key
    ai_compat_url: str = ""           # z. B. https://bild-ki.example.org/v1 (nur https)
    ai_compat_key: str | None = None  # PS_AI_COMPAT_KEY in .env, Vorrang hat der Key aus den Einstellungen
    ai_compat_model: str = ""

    # --- Zugangsschutz (SP-16, ADR-007) ---------------------------------------------
    auth_db: Path = PROJECT_DIR / "data" / "portrait.db"  # Benutzer + Sessions (SQLite)
    session_hours: float = 12.0       # danach erneut anmelden (Höchstdauer ab Anmeldung)
    session_idle_hours: float = 8.0   # SP-107: so lange ohne Anfrage -> erneut anmelden (0 = keine Leerlaufgrenze)
    login_max_failures_user: int = 5  # Fehlversuche je Benutzername ...
    login_max_failures_ip: int = 20   # ... bzw. je IP-Adresse ...
    login_window_min: float = 15.0    # ... innerhalb dieses Fensters -> HTTP 429
    process_per_hour: int = 60        # Uploads je Benutzer und Stunde (schützt auch OpenAI-Kosten)
    # IPs von Reverse-Proxys (NPM), deren X-Forwarded-For/-Proto übernommen werden. Komma-getrennt.
    trusted_proxies: str = "127.0.0.1"
    # --- Schutzschicht Internet (SP-95, security.py) ---
    max_json_kb: int = 2048           # Bodies ohne Datei-Upload (JSON/Formular); Datei-Uploads: max_upload_mb + 2
    sec_alert_score: int = 30         # Punkte je IP in 10 min -> Alarm (Log/Audit/Mail an Admins)
    sec_ban_score: int = 60           # ... -> IP vorübergehend gesperrt (403)
    sec_ban_minutes: float = 30.0
    # Schlüssel für Geheimnisse in der DB (SMTP-Passwort), Fernet-Format. Nur in .env! (SP-24)
    secret_key: str | None = None

    # --- Einladungslinks (SP-30, ADR-008) -------------------------------------------
    invite_days: float = 14.0         # Gültigkeit eines Einladungslinks
    invite_tries_per_hour: int = 20   # Aufnahmen je Link und Stunde (Entwurf ersetzt den vorherigen)
    invite_ip_per_hour: int = 120     # Anfragen mit Link je IP und Stunde (bremst Missbrauch/Raten)

    # --- Hintergrund-Aufgaben (SP-37): Erinnerungen, Austritts-Löschung, "Foto veraltet" ----------------
    scheduler_enabled: bool = True
    scheduler_interval_s: int = 600   # alle 10 Minuten
    scheduler_first_delay_s: int = 60  # nach dem Start kurz warten (Dienst soll erst hochfahren)

    # --- Datenschutz ---------------------------------------------------------------
    retention_hours: int = 72         # Entwürfe (Einladungen) älter als das werden gelöscht
    # SP-23 Galerie: Q10 (2026-11-10): Portraits bleiben, bis die Person austritt -> keine automatische
    # Löschung (0). Gelöscht wird beim Austritt im Verzeichnis (Nachfrist) oder gezielt in der Galerie (Q28).
    portrait_retention_days: float = 0.0


settings = Settings()
