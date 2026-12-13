# Test-Report – 2026-12-13 21:55  (Commit a4a152c)

## Lint (ruff)
```
All checks passed!
```
## pytest 
```
........................................................................ [ 20%]
................................................s....................... [ 41%]
........................................................................ [ 62%]
........................................................................ [ 83%]
.......................................................                  [100%]
Speicher pytest: Spitze 1414 MB (Grenze 5500 MB, Freistellung isnet-general-use)
=========================== short test summary info ============================
SKIPPED [1] tests/test_corpus.py:86: Profil wird abgelehnt – Ausrichtung nicht maßgeblich
342 passed, 1 skipped in 328.44s (0:05:28)
```
## Live-Smoke-Test (http://localhost:8000)
{"ok":true,"version":"0.1.0","seg_model":"birefnet-general-lite","openai":true}
POST /api/process ohne Login -> 401 (erwartet 401)
POST /api/process mit Login -> übersprungen (nur 5701 MB frei, 8-GB-Grenze)
GET /api/invite mit Einladungs-Token (ohne Login) -> 200 (erwartet 200)

**Ergebnis: GRÜN**
