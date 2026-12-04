"""Load rule files. YAML for people, JSON for the browser build.

The web app runs in Pyodide without PyYAML, so scripts/build_web.py converts
every YAML file to JSON. Both formats load through this one function.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def load_data(path: str | Path) -> Any:
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    if p.suffix == ".json":
        return json.loads(text)
    import yaml  # only needed for YAML files

    return yaml.safe_load(text)


def rule_files(folder: str | Path) -> list[Path]:
    f = Path(folder)
    return sorted([*f.glob("*.yaml"), *f.glob("*.json")])
