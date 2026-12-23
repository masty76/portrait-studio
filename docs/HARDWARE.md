# Hardware- und Systemanforderungen

Portrait-Studio rechnet alles auf der **CPU**. Eine GPU wird nicht gebraucht und auch nicht genutzt (ADR-024).
Die Zahlen unten sind Messwerte auf 4 Kernen (x86_64) aus der Entwicklung. Quellen: [`ARCHITEKTUR.md`](ARCHITEKTUR.md),
ADR-015/-017/-035 in [`DECISIONS.md`](DECISIONS.md).

## Kurzfassung

| | Minimum | Empfohlen | Für bestes Freistellungsmodell |
|---|---|---|---|
| CPU | 2 Kerne x86_64 oder ARM64 | 4 Kerne | 4+ Kerne |
| RAM | 4 GB | **8 GB** | 12 GB oder mehr |
| Speicherplatz | 6 GB frei | 20 GB | 20 GB + Fotos |
| Betriebssystem | Debian 13 / Ubuntu 26.04 (Python ≥ 3.13) | **Debian 13 „trixie“** | dto. |
| Freistellungsmodell | isnet-general-use | isnet-general-use | birefnet-general-lite |
| Zeit je Foto | ~3–4 s (geschätzt) | ~1.7 s | ~6–7 s |

Der Installer wählt das Modell automatisch nach Arbeitsspeicher: ab etwa 11 GB BiRefNet-lite, darunter isnet.

## Arbeitsspeicher im Detail

| Zustand | Speicher |
|---|---|
| Dienst direkt nach dem Start | ~0.1 GB |
| Nach der ersten Aufnahme mit isnet (Modelle bleiben geladen) | ~1–1.5 GB |
| Spitze während einer Aufnahme mit isnet | ~1.1–1.7 GB |
| Spitze während einer Aufnahme mit BiRefNet-lite | ~6.7 GB |
| Prüfung „Augen geschlossen“ (ADNet) zusätzlich | ~0.17 GB |
| Testlauf `scripts/run-tests.sh --all` | Spitze ~2 GB (Wächter bricht bei 5.5 GB ab) |

- Es läuft immer nur **eine** Freistellung gleichzeitig. Weitere Aufnahmen warten kurz und belegen keinen
  zusätzlichen Modellspeicher.
- **Speicherbremse:** Sind weniger als 8000 MB frei (`PS_HEAVY_MIN_FREE_MB`), nimmt der Dienst isnet statt
  BiRefNet-lite. So stürzt er bei 8 GB RAM nicht ab, zeigt aber in den Einstellungen an, welches Modell
  tatsächlich rechnet. BiRefNet-lite lohnt sich daher erst ab 10–12 GB.
- Die optionale KI-Veredelung über OpenAI belastet den Server kaum; ein lokales ComfyUI braucht eine eigene
  Maschine mit GPU.

## Speicherplatz

| Was | Größe |
|---|---|
| Python-Umgebung (`.venv`) | ~0.5 GB |
| Modelle mit isnet (YuNet, ADNet, isnet) | ~0.22 GB |
| zusätzlich BiRefNet-lite | ~0.17 GB |
| je Portrait: Master `cutout.png` + Metadaten | ~2–3 MB |
| je KI-Version (Bild + freigestellte Fassung) | ~1–2 MB |
| Vorschaubilder-Cache (`data/cache`) | wächst mit Nutzung, jederzeit löschbar |

Beispiel: 500 Personen mit je einem Portrait und einer KI-Version ergeben etwa 2–2.5 GB Fotodaten (gemessen im Schnitt ~4.5 MB je Aufnahme inkl. KI-Versionen). Backups zusätzlich einplanen.

## Netzwerk

- Eingehend: Port des Dienstes (Standard 8000) **nur vom Reverse-Proxy**. Nach außen nur 443 (und 80 für
  Let's Encrypt) am Proxy. Vollständige Port-Tabelle (ein- und ausgehend):
  [`INSTALLATION.md` → Firewall](INSTALLATION.md#firewall).
- **HTTPS ist Pflicht** für die Live-Kamera im Browser und für den Betrieb im Internet.
- Ausgehend: bei der Installation PyPI, GitHub und die Modell-Downloads (GitHub, eu-LISA). Im Betrieb optional
  SMTP, OpenAI-API und die Ziele der Anbindungen (SMB/SFTP/WebDAV/Webhook).

## Virtualisierung

| Umgebung | Hinweise |
|---|---|
| **Proxmox-LXC** (Entwicklungsumgebung) | Debian-13-Vorlage, unprivilegiert, 4 Kerne, 8 GB RAM, 32 GB Disk. Der Installer erkennt Container und lässt systemd-Sandbox-Optionen weg, die dort scheitern. |
| VM (Proxmox, VMware, Hyper-V, Cloud) | Debian 13 minimal, CPU-Typ „host“ (AVX2 beschleunigt ONNX Runtime). |
| Bare Metal / Mini-PC | gleich wie VM. |
| Docker | (noch) kein offizielles Image. |

## Browser und Geräte (Nutzer)

- Aktuelle Versionen von Safari (iOS), Chrome (Android/Desktop), Firefox, Edge.
- Live-Kamera braucht HTTPS und Kamerafreigabe; ohne Live-Kamera geht die normale Kamera- bzw. Dateiauswahl.
- Fotos: JPEG, PNG, WebP, HEIC/HEIF (iPhone), AVIF; bis 25 MB und 64 Megapixel.
