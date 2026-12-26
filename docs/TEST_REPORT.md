# Test-Report – 2026-12-26 14:31  (Commit 1e75eec)

## Lint (ruff)
```
All checks passed!
```
## pytest 
```
........................................................................ [ 15%]
........................................................................ [ 30%]
....s................................................................... [ 45%]
........................................................................ [ 61%]
........................................................................ [ 76%]
........................................................................ [ 91%]
........................................                                 [100%]
Speicher pytest: Spitze 1883 MB (Grenze 5500 MB, Freistellung isnet-general-use)
=========================== short test summary info ============================
SKIPPED [1] tests/test_corpus.py:86: Profil wird abgelehnt – Ausrichtung nicht maßgeblich
471 passed, 1 skipped in 586.08s (0:09:46)
```
## Live-Smoke-Test (http://localhost:8000)
{"ok":true,"version":"1.27.0","seg_model":"birefnet-general-lite","seg_model_effective":"isnet-general-use","openai":true}
POST /api/process ohne Login -> 401 (erwartet 401)
POST /api/process mit Login -> 200 (erwartet 200)
GET Vorschau 2:3 aus Vorlage -> 200 (erwartet 200)
POST /api/export einzeln -> image/jpeg (erwartet image/jpeg)
GET /api/invite mit Einladungs-Token (ohne Login) -> 200 (erwartet 200)

**Ergebnis: GRÜN**
