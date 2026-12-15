"""Fill every claim's 'extracted' blocks and write them for scripts/load.py (contracts/interfaces.md §1).

    data/claims/CLM-NNNN.json  ->  extract_claims()  ->  data/extracted/CLM-NNNN.json

Uses the configured extractor (src/config.py): the LLM with the regex fallback, or the regex extractor
when LLM_PROVIDER=none. Bills are extracted in parallel and rate-limited (LLM_CONCURRENCY, LLM_RPM).
data/extracted/ is gitignored and recreated by `make data`.

A claim is skipped when its extracted file is newer than its claim file; --force re-extracts all.
Test claims are extracted too (their inputs are allowed); no label file is read.

    python scripts/extract_all.py            # LLM_PROVIDER from .env
    LLM_PROVIDER=none python scripts/extract_all.py --force
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.config import get_settings  # noqa: E402  (after sys.path)
from src.extract.extract import extract_claims  # noqa: E402

CLAIMS_DIR = ROOT / "data" / "claims"
EXTRACTED_DIR = ROOT / "data" / "extracted"


def pending(force: bool) -> list[Path]:
    """Claim files whose extracted file is missing or older than the claim."""
    out = []
    for claim_file in sorted(CLAIMS_DIR.glob("CLM-*.json")):
        target = EXTRACTED_DIR / claim_file.name
        if force or not target.exists() or target.stat().st_mtime < claim_file.stat().st_mtime:
            out.append(claim_file)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--force", action="store_true", help="re-extract every claim")
    args = ap.parse_args(argv)

    if not CLAIMS_DIR.exists():
        raise SystemExit(f"{CLAIMS_DIR} not found: generate or import the claims first")
    todo = pending(args.force)
    settings = get_settings()
    print(
        f"extract_all: provider={settings.llm_provider} model={settings.llm_model or '-'} "
        f"claims to extract: {len(todo)} of {len(list(CLAIMS_DIR.glob('CLM-*.json')))}"
    )
    if not todo:
        return 0

    claims = [json.loads(p.read_text(encoding="utf-8")) for p in todo]
    started = time.perf_counter()
    filled = extract_claims(claims)  # parallel; never raises (regex fallback per bill)
    EXTRACTED_DIR.mkdir(parents=True, exist_ok=True)
    categories: Counter = Counter()
    for claim in filled:
        for bill in claim.get("bills") or []:
            categories[(bill.get("extracted") or {}).get("category")] += 1
        tmp = EXTRACTED_DIR / f"{claim['claim_id']}.json.tmp"
        tmp.write_text(json.dumps(claim, indent=4, ensure_ascii=False), encoding="utf-8")
        tmp.replace(EXTRACTED_DIR / f"{claim['claim_id']}.json")
    print(
        f"extract_all: wrote {len(filled)} claims ({sum(categories.values())} bills) to "
        f"{EXTRACTED_DIR.relative_to(ROOT)} in {time.perf_counter() - started:.1f} s; "
        f"categories: {dict(sorted(categories.items(), key=lambda kv: str(kv[0])))}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
