# Test-Report – 2026-12-23 21:27  (Commit cdb4e34)

## Lint (ruff)
```
All checks passed!
```
## pytest 
```
........................................................................ [ 16%]
...................................................................s.... [ 32%]
........................................................................ [ 48%]
........................................................................ [ 64%]
........................................................................ [ 81%]
........................................................................ [ 97%]
............                                                             [100%]
Speicher pytest: Spitze 1889 MB (Grenze 5500 MB, Freistellung isnet-general-use)
=========================== short test summary info ============================
SKIPPED [1] tests/test_corpus.py:86: Profil wird abgelehnt – Ausrichtung nicht maßgeblich
443 passed, 1 skipped in 583.00s (0:09:42)
```
## Live-Smoke-Test (http://localhost:8000)
{"ok":true,"version":"1.23.0","seg_model":"birefnet-general-lite","seg_model_effective":"isnet-general-use","openai":true}
POST /api/process ohne Login -> 401 (erwartet 401)
POST /api/process mit Login -> 200 (erwartet 200)
GET Vorschau 2:3 aus Vorlage -> 200 (erwartet 200)
POST /api/export einzeln -> image/jpeg (erwartet image/jpeg)
GET /api/invite mit Einladungs-Token (ohne Login) -> 200 (erwartet 200)

**Ergebnis: GRÜN**
