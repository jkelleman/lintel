"""Copy the starter rules and sample data into the package.

`pip install lintel-evals` ships lintel/defaults/, and `lintel init` copies it
into a new project. The repo's top-level files stay the source of truth.

    python scripts/sync_defaults.py          # refresh lintel/defaults/
    python scripts/sync_defaults.py --check  # exit 1 if out of date (used in CI)
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "lintel" / "defaults"
FILES = ["lintel.yaml", "config/styleguide.yaml", "config/contracts.yaml", "config/origins.yaml",
         *[f"config/packs/{p.name}" for p in sorted((ROOT / "config" / "packs").glob("*.yaml"))],
         *[f"rubrics/{p.name}" for p in sorted((ROOT / "rubrics").glob("*.yaml"))],
         "content/agent_content.yaml", "datasets/assistant_cases.jsonl", "runs/baseline.jsonl", "runs/candidate.jsonl", "labels/human_labels.jsonl"]


def main() -> int:
    stale = [f for f in FILES if not (DEST / f).exists() or (DEST / f).read_bytes() != (ROOT / f).read_bytes()]
    extra = [p for p in DEST.rglob("*") if p.is_file() and str(p.relative_to(DEST)) not in FILES]
    if "--check" in sys.argv:
        if stale or extra:
            print("lintel/defaults is out of date. Run: python scripts/sync_defaults.py")
            return 1
        print("Package defaults are up to date.")
        return 0
    for f in FILES:
        (DEST / f).parent.mkdir(parents=True, exist_ok=True)
        (DEST / f).write_bytes((ROOT / f).read_bytes())
    for p in extra:
        p.unlink()
    print(f"Synced {len(FILES)} files into lintel/defaults/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
