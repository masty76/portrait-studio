# Test-Report – 2026-12-31 13:57  (Commit 7f9b10e)

## Lint (ruff)
```
All checks passed!
```
## pytest 
```
........................................................................ [ 13%]
........................................................................ [ 27%]
...........s............................................................ [ 40%]
........................................................................ [ 54%]
........................................................................ [ 67%]
........................................................................ [ 81%]
........................................................................ [ 94%]
............................                                             [100%]
Speicher pytest: Spitze 2021 MB (Grenze 5500 MB, Freistellung isnet-general-use)
=========================== short test summary info ============================
SKIPPED [1] tests/test_corpus.py:86: Profil wird abgelehnt – Ausrichtung nicht maßgeblich
531 passed, 1 skipped in 555.85s (0:09:15)
```
## Korpus mit MODNet (PS_TEST_SEG_MODEL=modnet)
```
................................s.......................                 [100%]
Speicher pytest: Spitze 1161 MB (Grenze 5500 MB, Freistellung modnet)
=========================== short test summary info ============================
SKIPPED [1] tests/test_corpus.py:86: Profil wird abgelehnt – Ausrichtung nicht maßgeblich
55 passed, 1 skipped in 33.91s
```
## Live-Smoke-Test (http://localhost:8000)
{"ok":true,"version":"1.31.1","seg_model":"birefnet-general-lite","seg_model_effective":"isnet-general-use","openai":true}
POST /api/process ohne Login -> 401 (erwartet 401)
POST /api/process mit Login -> 200 (erwartet 200)
GET Vorschau 2:3 aus Vorlage -> 200 (erwartet 200)
POST /api/export einzeln -> image/jpeg (erwartet image/jpeg)
GET /api/invite mit Einladungs-Token (ohne Login) -> 200 (erwartet 200)

**Ergebnis: GRÜN**
