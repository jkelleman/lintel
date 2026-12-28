"""Send each piece of agent content to the right review queue, by its origin.

The rules live in config/origins.yaml. A record says where the content came from
(authored, generated, retrieved or adapted), and lintel checks that it carries
what that origin's review needs. lintel can't detect an origin on its own.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from .data import load_data
from .models import read_jsonl


@dataclass
class Routed:
    id: str
    origin: str
    queue: str
    review: str
    owner: str = ""
    problems: list[dict[str, str]] = field(default_factory=list)   # {"field", "why"}

    @property
    def ready(self) -> bool:
        return not self.problems

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "ready": self.ready}


def load_origins(path: str | Path) -> dict[str, Any]:
    return load_data(path)


def load_records(path: str | Path) -> list[dict[str, Any]]:
    """A YAML or JSON list, or one JSON object per line in a .jsonl file."""
    p = Path(path)
    if p.suffix == ".jsonl":
        rows = read_jsonl(p)
    else:
        try:
            rows = load_data(p)
        except ValueError as e:
            raise ValueError(f"{p.name} isn't valid JSON ({e}).") from None
        except Exception as e:  # yaml.YAMLError, without importing yaml here
            if type(e).__module__.startswith("yaml"):
                raise ValueError(f"{p.name} isn't valid YAML ({e}).") from None
            raise
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{p.name} needs a list of content records, each with an id and an origin.")
    for n, r in enumerate(rows, start=1):
        if not isinstance(r, dict):
            raise ValueError(f"Record {n} in {p.name} isn't a set of fields. Each record needs an id and an origin.")
    return rows


def _filled(value: Any) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    return value not in (None, [], {})


def _is_date(value: Any) -> bool:
    try:
        date.fromisoformat(str(value).strip())   # YAML may already have parsed it
        return True
    except ValueError:
        return False


def route(records: list[dict[str, Any]], cfg: dict[str, Any]) -> list[Routed]:
    origins, unlabeled = cfg["origins"], cfg["unlabeled"]
    out: list[Routed] = []
    seen: set[str] = set()
    for n, r in enumerate(records, start=1):
        rid = str(r["id"]).strip() if _filled(r.get("id")) else ""
        origin = str(r["origin"]).strip().lower() if _filled(r.get("origin")) else ""
        owner = str(r["owner"]).strip() if _filled(r.get("owner")) else ""
        rule = origins.get(origin)

        if rule:
            queue = rule["queue"]
            if rule.get("one_queue_per"):
                key = r.get(rule["one_queue_per"])
                queue += f": {str(key).strip()}" if _filled(key) else f": no {rule['one_queue_per']} yet"
            item = Routed(rid or f"record {n}", origin, queue, rule["review"], owner)
            for name, why in rule["needs"].items():
                if not _filled(r.get(name)):
                    item.problems.append({"field": name, "why": why})
                elif name == "last_reviewed" and not _is_date(r[name]):
                    item.problems.append({"field": name, "why": f'"{r[name]}" isn\'t a date. Use the form 2026-12-16.'})
        else:
            item = Routed(rid or f"record {n}", origin, unlabeled["queue"], "Label the origin first.", owner)
            known = ", ".join(origins)
            why = f'"{origin}" isn\'t one of: {known}.' if origin else f"{unlabeled['why']} Use one of: {known}."
            item.problems.append({"field": "origin", "why": why})

        if not rid:
            item.problems.append({"field": "id", "why": "Reviewers need a name for the content they're checking."})
        elif rid in seen:
            item.problems.append({"field": "id", "why": "Another record already uses this id."})
        seen.add(rid)
        out.append(item)
    return out


def by_queue(items: list[Routed]) -> dict[str, list[Routed]]:
    queues: dict[str, list[Routed]] = {}
    for i in items:
        queues.setdefault(i.queue, []).append(i)
    return queues
