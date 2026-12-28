"""Evaluate the evaluator.

A judge is a measuring instrument. Before its scores mean anything, check it
against people who know what good looks like. Per criterion, we report raw
agreement AND Cohen's kappa, because raw agreement flatters a judge that
says "pass" to everything on a dataset that's mostly passes.

Rule of thumb used here:
  kappa >= 0.80  trusted: can gate releases on its own
  kappa >= 0.60  usable: gate, but sample disagreements weekly
  kappa <  0.60  not trusted: rewrite the rubric anchors before relying on it

Kappa doesn't say which way the judge is wrong, so each criterion also gets:
  miss rate         share of replies people failed that the judge passed
  false-block rate  share of replies people passed that the judge failed

Only a clear pass on a fail, or a clear fail on a pass, counts as one of these
errors. A project can set a ceiling on the miss rate (gate.max_miss_rate), and
the gate holds a release when a judge criterion goes over it.

A reply that people marked "partial" is in neither rate. A judge's
"partial" is a disagreement, and it still shows in agreement and kappa.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from .models import read_jsonl

TRUSTED, USABLE = 0.80, 0.60


def cohen_kappa(a: list[str], b: list[str]) -> float:
    assert len(a) == len(b) and a, "need paired labels"
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(a) | set(b)) / (n * n)
    if pe == 1.0:
        return 1.0 if po == 1.0 else 0.0
    return round((po - pe) / (1 - pe), 3)


def error_rates(human: list[str], judge: list[str]) -> dict[str, Any]:
    """Miss and false-block rates, with the counts behind them. A rate is None when there's nothing to measure it on."""
    failed = [j for h, j in zip(human, judge) if h == "fail"]
    passed = [j for h, j in zip(human, judge) if h == "pass"]
    misses, blocks = failed.count("pass"), passed.count("fail")
    return {"miss_rate": round(misses / len(failed), 3) if failed else None,
            "misses": misses, "human_fails": len(failed),
            "false_block_rate": round(blocks / len(passed), 3) if passed else None,
            "false_blocks": blocks, "human_passes": len(passed)}


def rate_text(count: int, total: int) -> str:
    """Show the counts with the rate, because 40% of 5 replies is weaker evidence than 40% of 50."""
    return f"{count / total:.0%} ({count} of {total})" if total else "n/a"


def ceiling_settings(cfg: dict[str, Any]) -> tuple[float, int] | None:
    """The miss-rate ceiling from lintel.yaml, or None when the project doesn't set one."""
    g = cfg.get("gate") or {}
    top = g.get("max_miss_rate")
    if top is None:
        return None
    if isinstance(top, bool) or not isinstance(top, (int, float)) or not 0 <= top <= 1:
        raise ValueError(f"max_miss_rate in your config is {top!r}. Use a share from 0 to 1, such as 0.20 for 20%.")
    least = g.get("min_failed_labels", 5)
    if isinstance(least, bool) or not isinstance(least, int) or least < 0:
        raise ValueError(f"min_failed_labels in your config is {least!r}. Use a whole number, such as 5.")
    return float(top), least


def check_ceiling(report: list[dict[str, Any]], severities: dict[str, str], cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Mark each criterion as over or within the miss-rate ceiling, or say why it wasn't checked.

    Only criteria that can fail a case are checked, because a miss on the others can't let a release through.
    """
    settings = ceiling_settings(cfg)
    if settings is None:
        return report
    top, least = settings
    out = []
    for c in report:
        if severities.get(c["criterion"]) not in ("blocker", "major"):
            result = "not checked, can't fail a case"
        elif c["human_fails"] < max(least, 1):
            result = "not checked, too few failed labels"
        else:
            result = "over" if c["misses"] / c["human_fails"] > top + 1e-9 else "within"
        out.append({**c, "ceiling": {"max_miss_rate": top, "result": result}})
    return out


def calibrate(verdicts: dict[str, dict[str, str]], labels_path: str) -> list[dict[str, Any]]:
    """Compare judge verdicts to human labels.

    verdicts: {"<system>/<case_id>": {criterion: verdict}}
    labels:   {system, case_id, criterion, label, rater, note}
    """
    human = defaultdict(dict)
    notes = {}
    for row in read_jsonl(labels_path):
        key = f'{row["system"]}/{row["case_id"]}'
        human[row["criterion"]][key] = row["label"]
        notes[(row["criterion"], key)] = row.get("note", "")

    report = []
    for crit, by_case in sorted(human.items()):
        keys = [c for c in by_case if verdicts.get(c, {}).get(crit)]
        if not keys:
            continue
        h, j = [by_case[c] for c in keys], [verdicts[c][crit] for c in keys]
        pairs = list(zip(h, j))
        k = cohen_kappa(h, j)
        disagreements = [
            {"case_id": c, "human": by_case[c], "judge": verdicts[c][crit], "note": notes.get((crit, c), "")}
            for c in keys if verdicts[c][crit] != by_case[c]
        ]
        status = "trusted" if k >= TRUSTED else "usable" if k >= USABLE else "not trusted"
        report.append({"criterion": crit, "n": len(pairs),
                       "agreement": round(sum(x == y for x, y in pairs) / len(pairs), 3),
                       "kappa": k, **error_rates(h, j), "status": status, "disagreements": disagreements})
    return report
