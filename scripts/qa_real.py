"""SP-61: Qualitätsprüflauf über die echten Portraits der App (nur lesend, lokal, Q15).

Aufruf: .venv/bin/python -m scripts.qa_real [--out data/qa/real]
Ergebnis: report.md / report.json / sheet.jpg im Ausgabeordner (unter data/ -> nie ins Git, nie an externe Dienste).
Speicher: nur YuNet + Bildverarbeitung (< 500 MB), läuft problemlos neben dem Dienst.
"""
import argparse
from pathlib import Path

from portrait_studio import qacheck
from portrait_studio.config import settings

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--out", type=Path, default=settings.data_dir / "qa" / "real")
args = ap.parse_args()
r = qacheck.run(settings.auth_db, settings.data_dir / "jobs", args.out, settings)
print(f"{r['n']} Portraits geprüft, {r['with_findings']} mit Befund -> {args.out / 'report.md'}")
for model, v in r["by_model"].items():
    print(f"  {model}: n={v['n']} halbtransparent={v['soft_frac']:.3f}"
          f" Löcher={v['hole_frac']:.4f} Flecken={v['island_frac']:.4f}")
