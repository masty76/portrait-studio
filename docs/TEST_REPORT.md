# Test-Report – 2026-12-23 07:50  (Commit e7dacd4)

## Lint (ruff)
```
All checks passed!
```
## pytest 
```
........................................................................ [ 17%]
...................................................................s.... [ 34%]
........................................................................ [ 51%]
........................................................................ [ 69%]
........................................................................ [ 86%]
........................................................                 [100%]
Speicher pytest: Spitze 2065 MB (Grenze 5500 MB, Freistellung isnet-general-use)
=========================== short test summary info ============================
SKIPPED [1] tests/test_corpus.py:86: Profil wird abgelehnt – Ausrichtung nicht maßgeblich
415 passed, 1 skipped in 583.67s (0:09:43)
```
## Live-Smoke-Test (http://localhost:8000)
{"ok":true,"version":"1.21.0","seg_model":"birefnet-general-lite","seg_model_effective":"isnet-general-use","openai":true}
POST /api/process ohne Login -> 401 (erwartet 401)
POST /api/process mit Login -> 200 (erwartet 200)
GET Vorschau 2:3 aus Vorlage -> 200 (erwartet 200)
POST /api/export einzeln -> image/jpeg (erwartet image/jpeg)
GET /api/invite mit Einladungs-Token (ohne Login) -> 200 (erwartet 200)

**Ergebnis: GRÜN**
