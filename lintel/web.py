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

from .data import load_data
from .judge import can_be_na, load_rubrics, render_transcript
from .lint import KINDS, lint_text, load_styleguide, with_packs
from .report import compare, to_html
from .runner import evaluate, gate, load_config, summarize
from .trust import apply_trust, waiting_reasons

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


def _pack_paths(root: str | Path, pack: str) -> list[Path]:
    """Rule packs live in config/packs/ as JSON (web bundle) or YAML (repo)."""
    if not pack:
        return []
    folder = Path(root) / "config" / "packs"
    for ext in (".json", ".yaml"):
        if (folder / f"{pack}{ext}").exists():
            return [folder / f"{pack}{ext}"]
    raise ValueError(f"lintel couldn't find the rule pack \"{pack}\".")


def _guide(root: str, pack: str = "", extra_rules_json: str = "[]") -> dict[str, Any]:
    guide = with_packs(load_styleguide(_config(root)["paths"]["styleguide"]), _pack_paths(root, pack))
    return {**guide, "phrases": [*guide["phrases"], *_clean_rules(extra_rules_json)]}


def _ok(data: dict[str, Any]) -> str:
    return json.dumps({"ok": True, **data}, ensure_ascii=False)


def _error(message: str) -> str:
    return json.dumps({"ok": False, "error": message}, ensure_ascii=False)


def standard(root: str, pack: str = "") -> str:
    """Summarize the style guide so the page can show what it checks."""
    guide = _guide(root, pack)
    phrases = [{"id": r["id"], "severity": r["severity"], "why": r["why"], "examples": r.get("match", [])[:3]}
               for r in guide.get("phrases", [])]
    casing = [r["name"] for r in guide.get("casing", [])]
    note = load_data(_pack_paths(root, pack)[0]).get("source_note", "") if pack else ""
    terms = [{"id": r["id"], "severity": r["severity"], "why": r["why"], "preferred": r["preferred"], "avoid": r["avoid"]}
             for r in guide.get("terminology", [])]
    return _ok({"phrases": phrases, "terms": terms, "casing": casing, "source_note": note, "structure": guide.get("structure", {})})


def lint_reply(root: str, text: str, locale: str = "en", extra_rules_json: str = "[]",
               pack: str = "", kind: str = "reply") -> str:
    if not text.strip():
        return _error("Paste some text to check.")
    try:
        findings = lint_text(text, _guide(root, pack, extra_rules_json), locale, kind=kind if kind in KINDS else "reply")
    except ValueError as e:
        return _error(str(e))
    return _ok({"findings": [f.to_dict() for f in findings]})


def run_check(root: str, traces_text: str, baseline_text: str = "", cases_text: str = "",
              labels_text: str = "", extra_rules_json: str = "[]", pack: str = "") -> str:
    """Run the full ladder. Empty cases_text means use the sample cases."""
    if not traces_text.strip():
        return _error("Add a file of conversations to check.")
    cfg = _config(root)
    try:
        extra = [r for p in _pack_paths(root, pack) for r in load_data(p).get("phrases", [])] + _clean_rules(extra_rules_json)
    except ValueError as e:
        return _error(str(e))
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
            labels = None
            if labels_text.strip():
                labels = t / "labels.jsonl"
                labels.write_text(labels_text, encoding="utf-8")
            calib, decides, waiting = apply_trust(run, base, labels, cfg)
        except ValueError as e:
            return _error(str(e))
        except Exception as e:  # unexpected shape in an uploaded file
            return _error(f"lintel couldn't read these files: {type(e).__name__}: {e}")
    diff = compare(base, run) if base else None
    verdict = gate(run, cfg, base, waiting_reasons(waiting, decides))
    s = summarize(run)
    rubric = {f'{r["id"]}.{c["id"]}': c for r in load_rubrics(cfg["paths"]["rubrics"]) for c in r["criteria"]}
    results = run.by_id()
    # Everything a person needs to grade a reply. The judge's grade stays out so it doesn't sway theirs.
    to_grade = [{**{k: v for k, v in w.items() if k != "judge"}, "question": " ".join(rubric[w["criterion"]]["question"].split()),
                 "scale": {**rubric[w["criterion"]]["scale"], **({"na": rubric[w["criterion"]]["na"]} if can_be_na(rubric[w["criterion"]]) else {})},
                 "title": results[w["case_id"]].case.title,
                 "conversation": render_transcript(results[w["case_id"]].trace),
                 "documents": [f'{d.get("title", "")}: {d.get("text", "")}' for d in results[w["case_id"]].case.context.get("docs", [])]}
                for w in waiting]
    return _ok({
        "summary": {"cases": s["cases"], "passed": s["passed"], "pass_rate": s["pass_rate"],
                    "blockers": s["failures_by_severity"].get("blocker", 0),
                    "majors": s["failures_by_severity"].get("major", 0),
                    "regressions": sum(d["change"] == "regressed" for d in diff or [])},
        "gate": {"ship": verdict[0], "reasons": verdict[1], "only_grades_left": bool(waiting) and gate(run, cfg, base)[0]},
        "waiting": to_grade,
        "reply_ids": run.reply_ids(),
        "system": run.system,
        "html": to_html(run, verdict, diff, calib, base, decides),
    })


def sample(root: str, extra_rules_json: str = "[]", pack: str = "", grades_text: str = "") -> str:
    root = Path(root)
    read = lambda p: (root / p).read_text(encoding="utf-8")
    return run_check(str(root), read("runs/candidate.jsonl"), read("runs/baseline.jsonl"), "",
                     read("labels/human_labels.jsonl").rstrip("\n") + "\n" + grades_text, extra_rules_json, pack)
