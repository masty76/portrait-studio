# Test-Report – 2026-12-22 09:51  (Commit 61cec59)

## Lint (ruff)
```
All checks passed!
```
## pytest 
```
........................................................................ [ 17%]
...................................................................s.... [ 35%]
........................................................................ [ 53%]
........................................................................ [ 71%]
........................................................................ [ 89%]
..........................................                               [100%]
Speicher pytest: Spitze 1620 MB (Grenze 5500 MB, Freistellung isnet-general-use)
=========================== short test summary info ============================
SKIPPED [1] tests/test_corpus.py:86: Profil wird abgelehnt – Ausrichtung nicht maßgeblich
401 passed, 1 skipped in 428.65s (0:07:08)
```
## Live-Smoke-Test (http://localhost:8000)
{"ok":true,"version":"1.19.1","seg_model":"birefnet-general-lite","seg_model_effective":"isnet-general-use","openai":true}
POST /api/process ohne Login -> 401 (erwartet 401)
POST /api/process mit Login -> 200 (erwartet 200)
GET Vorschau 2:3 aus Vorlage -> 200 (erwartet 200)
POST /api/export einzeln -> image/jpeg (erwartet image/jpeg)
GET /api/invite mit Einladungs-Token (ohne Login) -> 200 (erwartet 200)

**Ergebnis: GRÜN**
