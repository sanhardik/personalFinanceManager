#!/usr/bin/env python3
"""
Load World Rules revenue-exposure CSVs into the app via PUT /api/world-rules/exposure.

Usage:
  python3 scripts/load_exposure.py --base http://10.0.0.73 --dry-run
  python3 scripts/load_exposure.py --base http://10.0.0.73

Reads docs/rules-analysis/exposure_research_{us,asx,etf}.csv (local only, not committed).
CSV as_of values are fiscal labels, so the API as_of is today's date and the original
label/basis/confidence go into each row's note. Rows load with the CSV's needs_review flag.
Stdlib only.
"""
import argparse
import csv
import json
import sys
import urllib.request
from collections import defaultdict
from datetime import date
from pathlib import Path

FILES = ["exposure_research_us.csv", "exposure_research_asx.csv", "exposure_research_etf.csv"]


def load(folder: Path) -> dict:
    out = defaultdict(list)
    for name in FILES:
        for r in csv.DictReader(open(folder / name, newline="", encoding="utf-8")):
            note = f"{r['basis']}/{r['confidence']}; {r['as_of']}; {r['note']}".strip("; ")
            out[r["security_code"]].append({
                "country_code": r["country_code"], "weight": float(r["weight"]),
                "source": (r["source"] or "")[:300], "note": note,
                "needs_review": r["needs_review"].strip().lower() == "true",
            })
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000", help="app origin, no /api")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    folder = Path(__file__).resolve().parents[1] / "docs" / "rules-analysis"
    data = load(folder)
    bad = 0
    for code, rows in sorted(data.items()):
        total = sum(r["weight"] for r in rows)
        flag = "" if abs(total - 1) <= 0.01 else "  <-- weights do not sum to 1"
        bad += bool(flag)
        print(f"{code:8} {len(rows):2} countries  sum={total:.4f}{flag}")
        if a.dry_run or flag:
            continue
        body = {
            "security_code": code, "as_of": date.today().isoformat(),
            "needs_review": any(r["needs_review"] for r in rows),
            "items": [{k: r[k] for k in ("country_code", "weight", "source", "note")} for r in rows],
        }
        req = urllib.request.Request(
            f"{a.base}/api/world-rules/exposure", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"}, method="PUT")
        with urllib.request.urlopen(req, timeout=30) as resp:
            assert resp.status == 200, resp.status
    print(f"{len(data)} securities {'checked' if a.dry_run else 'loaded'}; {bad} problems")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
