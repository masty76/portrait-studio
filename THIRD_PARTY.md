# Lizenzen von Drittkomponenten

Portrait-Studio nutzt die folgenden Bibliotheken, Modelle und Testbilder. Ihre Lizenzen gelten unabhängig von der
Lizenz dieses Projekts (AGPL-3.0, siehe `LICENSE`). Modelle und Testbilder liegen **nicht** im Repository, sondern werden bei der Installation
bzw. für Tests geladen (`scripts/fetch-models.sh`, `python -m scripts.fetch_corpus`).

## Python-Pakete (requirements.txt)

| Paket | Version | Lizenz |
|---|---|---|
| cryptography | 50.0.2 | Apache-2.0 OR BSD-3-Clause |
| fastapi | 0.162.2 | MIT |
| httpx | 0.28.1 | BSD-3-Clause |
| numpy | 2.5.4 | BSD-3-Clause (u. a.) |
| onnxruntime | 1.31.1 | MIT |
| openai | 3.49.0 | Apache-2.0 |
| opencv-python-headless | 5.0.0.93 | Apache-2.0 |
| openpyxl | 3.1.5 | MIT |
| paramiko | 5.1.0 | LGPL-2.1 |
| pillow | 13.0.0 | MIT-CMU (HPND) |
| pillow-heif | 1.9.0 | BSD-3-Clause |
| pydantic-settings | 2.16.2 | MIT |
| pytest | 9.2.0 | MIT |
| python-multipart | 0.0.33 | Apache-2.0 |
| rembg | 2.0.87 | MIT |
| reportlab | 5.1.0 | BSD |
| ruff | 0.17.4 | MIT |
| segno | 1.6.6 | BSD-3-Clause |
| smbprotocol | 1.17.0 | MIT |
| uvicorn | 0.54.0 | BSD-3-Clause |

Hinweis: `paramiko` (SFTP-Anbindung) steht unter LGPL-2.1 und wird unverändert als Bibliothek genutzt.
`pytest` und `ruff` dienen nur der Entwicklung. Transitive Abhängigkeiten: `pip-licenses` bzw. `pip show`.

## Modelle

| Modell | Zweck | Herkunft | Lizenz |
|---|---|---|---|
| YuNet `face_detection_yunet_2023mar.onnx` | Gesichtserkennung + 5 Landmarken | [OpenCV Zoo](https://github.com/opencv/opencv_zoo) | MIT |
| ADNet `ADNet.onnx` | 98 Gesichtslandmarken („Augen geschlossen“) | OFIQ-Modellpaket von eu-LISA / [BSI OFIQ](https://github.com/BSI-OFIQ/OFIQ-Project) | MIT (`models/ADNet.LICENSE.md`) |
| isnet-general-use | Freistellung (Standard bei ≤ 8 GB RAM) | [rembg](https://github.com/danielgatis/rembg) / [DIS (IS-Net)](https://github.com/xuebinqin/DIS) | Apache-2.0 |
| BiRefNet-lite | Freistellung (beste Haarkanten) | [rembg](https://github.com/danielgatis/rembg) / [BiRefNet](https://github.com/ZhengPeng7/BiRefNet) | MIT |

Formel „Augen offen“: nach dem Quellcode von OFIQ (ISO/IEC 29794-5 Referenzimplementierung), eigene Umsetzung.

## Testbilder

- `tests/fixtures/astronaut.png`: NASA (Eileen Collins), via scikit-image – Public Domain.
- Hauptkorpus (21 Bilder, Wikimedia Commons): nur CC0 / Public Domain; Quelle und Autor je Bild in
  `tests/corpus/manifest.json`.
- Satz „Augen geschlossen“ (12 Bilder, Wikimedia Commons, Vorschaubilder 1280 px), Namensnennung:

| Datei | Autor | Lizenz / Quelle |
|---|---|---|
| `eyes/zu_dunkel_1.jpg` | Sandro Halank, Wikimedia Commons | [CC BY-SA 4.0](https://commons.wikimedia.org/wiki/File:2022-08-19_European_Championships_2022_%E2%80%93_Men%27s_200_Metres_by_Sandro_Halank%E2%80%93015.jpg) |
| `eyes/zu_dunkel_2.jpg` | OJjnr | [CC BY-SA 4.0](https://commons.wikimedia.org/wiki/File:African_Brides_18.jpg) |
| `eyes/zu_dunkel_3.jpg` | OJjnr | [CC BY-SA 4.0](https://commons.wikimedia.org/wiki/File:African_Brides_25.jpg) |
| `eyes/zu_dunkel_4.jpg` | Okkaokka | [CC BY-SA 4.0](https://commons.wikimedia.org/wiki/File:Angele_Anang_on_boat_(crop).jpg) |
| `eyes/zu_mittel_1.jpg` | Nori Picture | [CC BY 4.0](https://commons.wikimedia.org/wiki/File:191020_%EC%88%98%EC%9B%90FC_VS_%EC%84%9C%EC%9A%B8%EC%9D%B4%EB%9E%9C%EB%93%9C,_%EC%A1%B0%EC%9C%A0%EB%AF%BC_3.jpg) |
| `eyes/zu_mittel_2.jpg` | Rico Shen | [CC BY-SA 4.0](https://commons.wikimedia.org/wiki/File:2008TIBE_Day4_Hall1_ThemeSquare_Nanfang_Shuo.jpg) |
| `eyes/zu_mittel_3.jpg` | Explicit | [CC BY-SA 4.0](https://commons.wikimedia.org/wiki/File:250831_FC_%EC%84%9C%EC%9A%B8_vs_%EC%95%88%EC%96%91_(%EB%B0%B0%ED%98%84%EC%84%9C)_2.jpg) |
| `eyes/zu_hell_1.jpg` | Marek Ślusarczyk (Tupungato) Photo portfolio | [CC BY 3.0](https://commons.wikimedia.org/wiki/File:008_Faux_fur_-_jacket_hood_hemmed_with_faux_fur.jpg) |
| `eyes/zu_hell_2.jpg` | Ralf Lotys (Sicherlich) | [CC BY 4.0](https://commons.wikimedia.org/wiki/File:2024_Pol%E2%80%99and%E2%80%99Rock_-_Adam_Rudawski_(05).jpg) |
| `eyes/zu_hell_3.jpg` | Steffen Prößdorf | [CC BY-SA 4.0](https://commons.wikimedia.org/wiki/File:20180423_FIFA_Fu%C3%9Fball-WM_2018,_Pressevorstellung_ARD_und_ZDF_by_Stepro_StP_4055.jpg) |
| `eyes/zu_hell_4.jpg` | Pierre-Yves Beaudouin | [CC BY-SA 4.0](https://commons.wikimedia.org/wiki/File:2015_European_Artistic_Gymnastics_Championships_-_Vault_-_Medalists_04.jpg) |
| `eyes/zu_hell_5.jpg` | Nils Melckenbeeck | [CC BY-SA 4.0](https://commons.wikimedia.org/wiki/File:Bab_buelens-1522706281_(cropped).jpg) |

Die Testbilder werden nur zum automatischen Testen verwendet und nicht mit der Anwendung ausgeliefert.
