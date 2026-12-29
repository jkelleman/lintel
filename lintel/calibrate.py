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

trust.py uses these numbers to decide whether the judge's grades count.

Only a clear pass on a fail, or a clear fail on a pass, counts as one of these
errors. A reply that people marked "partial" is in neither rate. A judge's
"partial" is a disagreement, and it still shows in agreement and kappa.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .models import read_jsonl

TRUSTED, USABLE = 0.80, 0.60
STRICTEST = {"fail": 3, "partial": 2, "pass": 1, "na": 0}


def people_grades(labels_path: str | Path, always_apply: frozenset[str] = frozenset()) -> list[dict[str, Any]]:
    """One grade per reply and criterion. When people disagree, the strictest grade counts, whatever the order of the rows.

    Rows with no label are skipped, because nobody has filled them in yet. So is "na" on a criterion the
    rubric says always applies, because it answers a question nobody asked.
    """
    grades: dict[tuple[str, ...], dict[str, Any]] = {}
    for row in read_jsonl(labels_path):
        if not row.get("label") or (row["label"] == "na" and row["criterion"] in always_apply):
            continue
        key = (row["system"], row["case_id"], row["criterion"], row.get("reply_id") or "")
        if key not in grades or STRICTEST.get(row["label"], -1) > STRICTEST.get(grades[key]["label"], -1):
            grades[key] = row
    return list(grades.values())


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


def kappa_text(kappa: float, *cutoffs: float) -> str:
    """Two decimals, or more when rounding would put it on the wrong side of a cutoff (0.598 instead of 0.60)."""
    cutoffs = cutoffs or (USABLE, TRUSTED)
    for digits in range(2, 7):
        text = f"{kappa:.{digits}f}"
        if all((float(text) >= cut) == (kappa >= cut) for cut in cutoffs):
            break
    return text


def rate_text(count: int, total: int) -> str:
    """Show the counts with the rate, because 40% of 5 replies is weaker evidence than 40% of 50."""
    return f"{count / total:.0%} ({count} of {total})" if total else "n/a"


def calibrate(verdicts: dict[str, dict[str, str]], labels_path: str,
              reply_ids: dict[str, str] | None = None, always_apply: frozenset[str] = frozenset()) -> list[dict[str, Any]]:
    """Compare judge verdicts to human labels.

    verdicts: {"<system>/<case_id>": {criterion: verdict}}
    labels:   {system, case_id, criterion, label, rater, note, reply_id}
    reply_ids: {"<system>/<case_id>": reply_id} for the replies the judge just graded. A label that names a
               different reply is left out, because it says nothing about this one. Labels without a reply_id count.
    """
    human = defaultdict(dict)
    notes = {}
    for row in people_grades(labels_path, always_apply):
        key = f'{row["system"]}/{row["case_id"]}'
        if row.get("reply_id") and reply_ids and reply_ids.get(key, row["reply_id"]) != row["reply_id"]:
            continue
        held = human[row["criterion"]].get(key)
        if held and STRICTEST.get(held, -1) >= STRICTEST.get(row["label"], -1):
            continue  # an older label with no reply_id covers the same reply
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
