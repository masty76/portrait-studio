# Test-Report – 2026-12-21 08:08  (Commit 3ec6e3e)

## Lint (ruff)
```
All checks passed!
```
## pytest 
```
........................................................................ [ 18%]
...................................................................s.... [ 36%]
........................................................................ [ 54%]
........................................................................ [ 72%]
........................................................................ [ 90%]
........................................                                 [100%]
Speicher pytest: Spitze 1658 MB (Grenze 5500 MB, Freistellung isnet-general-use)
=========================== short test summary info ============================
SKIPPED [1] tests/test_corpus.py:86: Profil wird abgelehnt – Ausrichtung nicht maßgeblich
399 passed, 1 skipped in 458.34s (0:07:38)
```
## Live-Smoke-Test (http://localhost:8000)
{"ok":true,"version":"1.19.0","seg_model":"birefnet-general-lite","openai":true}
POST /api/process ohne Login -> 401 (erwartet 401)
POST /api/process mit Login -> übersprungen (nur 6938 MB frei, 8-GB-Grenze)
GET /api/invite mit Einladungs-Token (ohne Login) -> 200 (erwartet 200)

**Ergebnis: GRÜN**
