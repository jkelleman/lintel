"""Entry points for the browser app.

The web app (docs/app.html) runs this module in Pyodide. Every function takes
plain strings and returns a JSON string, so JavaScript can call it directly.
The same functions work in regular Python, which is how the tests cover them.
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from .calibrate import calibrate
from .lint import lint_text, load_styleguide
from .report import compare, to_html
from .runner import evaluate, gate, load_config, summarize

SEVERITIES = ("minor", "major", "blocker")


def _config(root: str | Path) -> dict[str, Any]:
    root = Path(root)
    cfg_path = root / "lintel.json" if (root / "lintel.json").exists() else root / "lintel.yaml"
    cfg = load_config(cfg_path)
    cfg["paths"] = {k: str(root / v) for k, v in cfg["paths"].items()}
    return cfg


def _clean_rules(extra_rules_json: str) -> list[dict[str, Any]]:
    """Rules added in the browser. Keep only well-formed ones."""
    rules = []
    for i, r in enumerate(json.loads(extra_rules_json or "[]"), start=1):
        phrases = [p.strip() for p in r.get("match", []) if p and p.strip()]
        if not phrases:
            continue
        sev = r.get("severity", "minor")
        rules.append({
            "id": r.get("id") or f"custom.rule-{i}",
            "match": phrases,
            "severity": sev if sev in SEVERITIES else "minor",
            "locales": r.get("locales") or ["en"],
            "why": r.get("why") or "Added in the web app.",
            "suggest": r.get("suggest", ""),
        })
    return rules


def _ok(data: dict[str, Any]) -> str:
    return json.dumps({"ok": True, **data}, ensure_ascii=False)


def _error(message: str) -> str:
    return json.dumps({"ok": False, "error": message}, ensure_ascii=False)


def standard(root: str) -> str:
    """Summarize the style guide so the page can show what it checks."""
    guide = load_styleguide(_config(root)["paths"]["styleguide"])
    phrases = [{"id": r["id"], "severity": r["severity"], "why": r["why"], "examples": r["match"][:3]}
               for r in guide.get("phrases", [])]
    terms = [{"id": r["id"], "severity": r["severity"], "why": r["why"], "preferred": r["preferred"], "avoid": r["avoid"]}
             for r in guide.get("terminology", [])]
    return _ok({"phrases": phrases, "terms": terms, "structure": guide.get("structure", {})})


def lint_reply(root: str, text: str, locale: str = "en", extra_rules_json: str = "[]") -> str:
    if not text.strip():
        return _error("Paste an agent reply to check.")
    try:
        guide = load_styleguide(_config(root)["paths"]["styleguide"])
        guide = {**guide, "phrases": [*guide.get("phrases", []), *_clean_rules(extra_rules_json)]}
        findings = lint_text(text, guide, locale)
    except ValueError as e:
        return _error(str(e))
    return _ok({"findings": [f.to_dict() for f in findings]})


def run_check(root: str, traces_text: str, baseline_text: str = "", cases_text: str = "",
              labels_text: str = "", extra_rules_json: str = "[]") -> str:
    """Run the full ladder. Empty cases_text means use the sample cases."""
    if not traces_text.strip():
        return _error("Add a traces file to check.")
    cfg = _config(root)
    extra = _clean_rules(extra_rules_json)
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        (t / "traces.jsonl").write_text(traces_text, encoding="utf-8")
        if cases_text.strip():
            (t / "cases.jsonl").write_text(cases_text, encoding="utf-8")
            cfg["paths"]["dataset"] = str(t / "cases.jsonl")
        try:
            run = evaluate(t / "traces.jsonl", cfg, extra_phrases=extra)
            base = None
            if baseline_text.strip():
                (t / "baseline.jsonl").write_text(baseline_text, encoding="utf-8")
                base = evaluate(t / "baseline.jsonl", cfg, extra_phrases=extra)
            calib = None
            if labels_text.strip():
                (t / "labels.jsonl").write_text(labels_text, encoding="utf-8")
                keyed = {**(base.keyed_verdicts() if base else {}), **run.keyed_verdicts()}
                calib = calibrate(keyed, str(t / "labels.jsonl")) or None
        except ValueError as e:
            return _error(str(e))
        except Exception as e:  # unexpected shape in an uploaded file
            return _error(f"lintel couldn't read these files: {type(e).__name__}: {e}")
    diff = compare(base, run) if base else None
    verdict = gate(run, cfg, base)
    s = summarize(run)
    return _ok({
        "summary": {"cases": s["cases"], "passed": s["passed"], "pass_rate": s["pass_rate"],
                    "blockers": s["failures_by_severity"].get("blocker", 0),
                    "majors": s["failures_by_severity"].get("major", 0),
                    "regressions": sum(d["change"] == "regressed" for d in diff or [])},
        "gate": {"ship": verdict[0], "reasons": verdict[1]},
        "system": run.system,
        "html": to_html(run, verdict, diff, calib, base),
    })


def sample(root: str, extra_rules_json: str = "[]") -> str:
    root = Path(root)
    read = lambda p: (root / p).read_text(encoding="utf-8")
    return run_check(str(root), read("runs/candidate.jsonl"), read("runs/baseline.jsonl"), "",
                     read("labels/human_labels.jsonl"), extra_rules_json)
