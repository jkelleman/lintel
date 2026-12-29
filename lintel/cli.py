"""lintel command line.

  python -m lintel lint "Simply click on Export."           # rung 1 on any string
  python -m lintel run runs/candidate.jsonl --baseline runs/baseline.jsonl
  python -m lintel calibrate runs/candidate.jsonl           # judge vs. humans
  python -m lintel route content/agent_content.yaml         # review queues by origin
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .calibrate import calibrate, kappa_text, rate_text
from .data import load_data
from .lint import KINDS, lint_text, load_styleguide, with_packs
from .models import LAYERS
from .report import compare, to_html, to_markdown, write_reports
from .route import by_queue, load_origins, load_records, route
from .runner import evaluate, gate, load_config, summarize
from .trust import apply_trust, miss_text, trust_settings, waiting_reasons, who_decides


def _print_findings(fs) -> None:
    if not fs:
        print("✓ no findings")
    for f in fs:
        ev = f': "{f.evidence}"' if f.evidence else ""
        print(f"  {f.severity:<7} {f.check}{ev}\n          {f.message}" + (f"\n          fix: {f.suggestion}" if f.suggestion else ""))


def _error_rates(c) -> str:
    return (f"miss rate {rate_text(c['misses'], c['human_fails'])}, "
            f"false-block rate {rate_text(c['false_blocks'], c['human_passes'])}")


def _print_decides(decides) -> None:
    if decides:
        print("\n  who decides, for criteria that can fail a case")
        for crit, d in decides.items():
            print(f"    {d['decides']:<11} {crit}" + (f"\n                {d['why']}" if d["why"] else ""))


def cmd_lint(a, cfg) -> int:
    text = Path(a.text).read_text(encoding="utf-8") if Path(a.text).is_file() else a.text
    guide = with_packs(load_styleguide(cfg["paths"]["styleguide"]), a.pack or [])
    if a.lines:
        # One string per line, such as UI strings or error messages exported from a CMS.
        fs = []
        for n, line in enumerate(text.splitlines(), start=1):
            if line.strip():
                found = lint_text(line, guide, a.locale, kind=a.kind)
                if found:
                    print(f"line {n}: {line.strip()[:80]}")
                    _print_findings(found)
                fs += found
        if not fs:
            print("✓ no findings")
    else:
        fs = lint_text(text, guide, a.locale, kind=a.kind)
        _print_findings(fs)
    return 1 if any(f.severity in ("blocker", "major") for f in fs) else 0


def cmd_run(a, cfg) -> int:
    layers = tuple(a.layers.split(",")) if a.layers else LAYERS
    extra = [r for p in (a.pack or []) for r in load_data(p).get("phrases", [])]
    run = evaluate(a.traces, cfg, a.judge, layers, extra_phrases=extra)
    base = evaluate(a.baseline, cfg, a.judge, layers, extra_phrases=extra) if a.baseline else None
    labels = a.labels if a.labels and Path(a.labels).is_file() and "judge" in layers else None
    calib, decides, waiting = apply_trust(run, base, labels, cfg)
    diff = compare(base, run) if base else None
    verdict = gate(run, cfg, base, waiting_reasons(waiting, decides))

    s = summarize(run)
    ok, reasons = verdict
    print(f"\nChecking {run.system} with the {run.meta['judge']} judge")
    print(f"  {s['passed']}/{s['cases']} cases pass ({s['pass_rate']:.0%})")
    print("  failures by level: " + "  ".join(f"{k}={v}" for k, v in s["failures_by_layer"].items()))
    if diff:
        for d in diff:
            if d["change"] in ("regressed", "fixed"):
                print(f"  {d['change']:<9} {d['case_id']} {d['title']}")
    if calib:
        for c in calib:
            print(f"  judge κ {kappa_text(c['kappa']):>5}  {c['status']:<11} {c['criterion']}")
            print(f"                 {_error_rates(c)}")
    _print_decides(decides)
    print(f"\n  GATE: {'SHIP' if ok else 'HOLD'}" + ("" if ok else "\n   - " + "\n   - ".join(reasons)))

    name = a.name or run.system
    data = {"summary": s, "meta": run.meta, "gate": {"ship": ok, "reasons": reasons}, "diff": diff, "calibration": calib,
            "decides": decides, "waiting": waiting,
            "cases": [{"id": r.case.id, "passed": r.passed, "worst": r.worst,
                       "findings": [f.to_dict() for f in r.findings]} for r in run.results]}
    paths = write_reports(a.out, name, to_markdown(run, verdict, diff, calib, decides), to_html(run, verdict, diff, calib, base, decides), data)
    print("  reports: " + ", ".join(str(p) for p in paths))
    sheet = Path(a.out) / f"{name}-to-grade.jsonl"
    if waiting:
        sheet.write_text("".join(json.dumps(w, ensure_ascii=False) + "\n" for w in waiting), encoding="utf-8")
        print(f"  to grade: {sheet} ({len(waiting)} rows). Fill in each label, then add the rows to {a.labels}.")
    else:
        sheet.unlink(missing_ok=True)
    return 0 if ok or a.no_gate else 1


def cmd_calibrate(a, cfg) -> int:
    keyed, severities, replies, always_apply = {}, {}, {}, frozenset()
    for path in a.traces:
        run = evaluate(path, cfg, a.judge, ("judge",))
        keyed.update(run.keyed_verdicts())
        severities.update(run.severities)
        replies.update(run.reply_ids())
        always_apply |= run.always_apply
    report = calibrate(keyed, a.labels, replies, always_apply)
    for c in report:
        print(f"{c['criterion']:<34} n={c['n']:<3} agree={c['agreement']:.0%}  κ={kappa_text(c['kappa'])}  {c['status']}")
        print(f"    {_error_rates(c)}")
        print(f"    miss rate with this many labels: {miss_text(c)}")
        for d in c["disagreements"]:
            print(f"    {d['case_id']}: human={d['human']} judge={d['judge']}  {d['note']}")
    s = trust_settings(cfg)
    _print_decides(who_decides(report, severities, s) if s else {})
    if a.json:
        print(json.dumps(report, indent=2))
    return 0


def cmd_route(a, cfg) -> int:
    rules = Path(a.origins or cfg["paths"].get("origins", "config/origins.yaml"))
    for p, fix in ((rules, "Run `lintel init` to add the starter rules, or pass --origins with the path to yours."),
                   (Path(a.records), "Check the path to your content records.")):
        if not p.is_file():
            print(f"lintel couldn't find {p}. {fix}", file=sys.stderr)
            return 2
    try:
        items = route(load_records(a.records), load_origins(rules))
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    held = [i for i in items if not i.ready]
    if a.json:
        print(json.dumps([i.to_dict() for i in items], indent=2, ensure_ascii=False))
        return 1 if held else 0
    for queue, group in by_queue(items).items():
        print(f"\n{queue} ({len(group)})\n  {group[0].review}")
        for i in group:
            print(f"  {'✓' if i.ready else '✗'} {i.id}" + (f"  (owner: {i.owner})" if i.owner else ""))
            for p in i.problems:
                print(f"      fix {p['field']}: {p['why']}")
    print(f"\n{len(items) - len(held)}/{len(items)} records ready for review")
    return 1 if held else 0


def cmd_init(a) -> int:
    """Copy the starter rules and sample data into a folder."""
    src = Path(__file__).parent / "defaults"
    dest = Path(a.folder)
    written, skipped = [], []
    for f in sorted(p for p in src.rglob("*") if p.is_file()):
        rel = f.relative_to(src)
        target = dest / rel
        if target.exists() and not a.force:
            skipped.append(str(rel))
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(f.read_bytes())
        written.append(str(rel))
    for rel in written:
        print(f"  created {rel}")
    for rel in skipped:
        print(f"  kept    {rel} (already exists; use --force to replace)")
    print("\nNext: edit config/styleguide.yaml, then run")
    print("  lintel run runs/candidate.jsonl --baseline runs/baseline.jsonl")
    return 0


def main(argv=None) -> int:
    from . import __version__
    p = argparse.ArgumentParser(prog="lintel", description="Tests your AI agent before it ships.")
    p.add_argument("--config", default="lintel.yaml")
    p.add_argument("--version", action="version", version=f"lintel {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    i = sub.add_parser("init", help="Set up starter rules and sample data in a folder")
    i.add_argument("folder", nargs="?", default=".")
    i.add_argument("--force", action="store_true", help="replace files that already exist")

    l = sub.add_parser("lint", help="Run the style guide on a string or file")
    l.add_argument("text")
    l.add_argument("--locale", default="en")
    l.add_argument("--lines", action="store_true", help="check each line on its own, such as a file of UI strings")
    l.add_argument("--kind", choices=KINDS, default="reply", help="what the text is: an agent reply or a UI string")
    l.add_argument("--pack", action="append", help="add a rule pack, such as config/packs/autodesk-editorial.yaml")

    r = sub.add_parser("run", help="Run the full ladder on a trace file")
    r.add_argument("traces")
    r.add_argument("--baseline")
    r.add_argument("--judge", choices=["heuristic", "claude"], default="heuristic")
    r.add_argument("--labels", default="labels/human_labels.jsonl")
    r.add_argument("--layers", help="comma list, e.g. lint,contract")
    r.add_argument("--out", default="reports")
    r.add_argument("--name")
    r.add_argument("--no-gate", action="store_true", help="always exit 0")
    r.add_argument("--pack", action="append", help="add a rule pack's phrase rules")

    c = sub.add_parser("calibrate", help="Check judge agreement with human labels")
    c.add_argument("traces", nargs="+")
    c.add_argument("--labels", default="labels/human_labels.jsonl")
    c.add_argument("--judge", choices=["heuristic", "claude"], default="heuristic")
    c.add_argument("--json", action="store_true")

    o = sub.add_parser("route", help="Sort content records into review queues by origin")
    o.add_argument("records", help="YAML, JSON or JSONL list of content records")
    o.add_argument("--origins", help="path to the routing rules (default: config/origins.yaml)")
    o.add_argument("--json", action="store_true")

    a = p.parse_args(argv)
    if a.cmd == "init":
        return cmd_init(a)
    if not Path(a.config).is_file():
        print(f"lintel couldn't find {a.config} in this folder. Run `lintel init` to set up starter rules, "
              "or pass --config with the path to your config.", file=sys.stderr)
        return 2
    cfg = load_config(a.config)
    try:
        trust_settings(cfg)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    return {"lint": cmd_lint, "run": cmd_run, "calibrate": cmd_calibrate, "route": cmd_route}[a.cmd](a, cfg)


if __name__ == "__main__":
    sys.exit(main())
