"""Bundle lintel for the web app.

Writes docs/app/lintel-bundle.json: lintel's Python code, the rules converted
from YAML to JSON (the browser has no YAML parser), and the sample data.
The web app writes these files into Pyodide's file system and imports lintel.

    python scripts/build_web.py          # rebuild the bundle
    python scripts/build_web.py --check  # exit 1 if the bundle is out of date (used in CI)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "app" / "lintel-bundle.json"


def build() -> str:
    files: dict[str, str] = {}
    for py in sorted((ROOT / "lintel").glob("*.py")):
        files[f"lintel/{py.name}"] = py.read_text(encoding="utf-8")

    def as_json(src: Path, dest: str) -> None:
        files[dest] = json.dumps(yaml.safe_load(src.read_text(encoding="utf-8")), ensure_ascii=False, indent=1)

    as_json(ROOT / "config" / "styleguide.yaml", "config/styleguide.json")
    as_json(ROOT / "config" / "contracts.yaml", "config/contracts.json")
    as_json(ROOT / "config" / "origins.yaml", "config/origins.json")
    for r in sorted((ROOT / "rubrics").glob("*.yaml")):
        as_json(r, f"rubrics/{r.stem}.json")
    for pk in sorted((ROOT / "config" / "packs").glob("*.yaml")):
        as_json(pk, f"config/packs/{pk.stem}.json")

    cfg = yaml.safe_load((ROOT / "lintel.yaml").read_text(encoding="utf-8"))
    cfg["paths"]["styleguide"] = "config/styleguide.json"
    cfg["paths"]["contracts"] = "config/contracts.json"
    cfg["paths"]["origins"] = "config/origins.json"
    files["lintel.json"] = json.dumps(cfg, indent=1)

    for rel in ["datasets/assistant_cases.jsonl", "runs/baseline.jsonl", "runs/candidate.jsonl", "labels/human_labels.jsonl"]:
        files[rel] = (ROOT / rel).read_text(encoding="utf-8")

    version = next(l.split('"')[1] for l in (ROOT / "lintel" / "__init__.py").read_text().splitlines() if l.startswith("__version__"))
    return json.dumps({"version": version, "files": files}, ensure_ascii=False, indent=1, sort_keys=True) + "\n"


def main() -> int:
    bundle = build()
    if "--check" in sys.argv:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != bundle:
            print("docs/app/lintel-bundle.json is out of date. Run: python scripts/build_web.py")
            return 1
        print("Web bundle is up to date.")
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(bundle, encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)} ({len(bundle) // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
