"""Decide whose grade counts for each judge criterion.

A judge has to earn its say. Until it does, its grades are reported and people
decide. The rule depends on what a mistake costs:

  major     the judge's grades count at kappa >= min_kappa, measured on at least
            one reply people failed. Until then they're reported and block nothing.
  blocker   kappa, plus enough replies that people failed, plus a miss rate at
            or under the ceiling. Until all three hold, a person grades the
            release's replies on that criterion, and the release waits for them.

A person's grade always wins over the judge's grade for the same reply. It has
to carry the reply_id of that reply, so last week's grade can't clear this
week's rewrite. The same goes for the labels that let the judge earn its say.

This is off unless lintel.yaml has gate.judge_trust.
"""
from __future__ import annotations

from math import exp, lgamma, log, log1p
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .calibrate import STRICTEST, calibrate, people_grades, rate_text
from .judge import can_be_na, load_rubrics
from .models import Finding

if TYPE_CHECKING:
    from .runner import Run

DEFAULTS = {"min_kappa": 0.60, "max_miss_rate": 0.05, "min_failed_labels": 20}


def trust_settings(cfg: dict[str, Any]) -> dict[str, Any] | None:
    """The gate.judge_trust settings, or None when the project hasn't turned them on."""
    given = (cfg.get("gate") or {}).get("judge_trust")
    if given is None:
        return None
    if not isinstance(given, dict) or set(given) - set(DEFAULTS):
        raise ValueError(f"judge_trust in your config takes these settings: {', '.join(DEFAULTS)}.")
    s = {**DEFAULTS, **given}
    for key in ("min_kappa", "max_miss_rate"):
        if isinstance(s[key], bool) or not isinstance(s[key], (int, float)) or not 0 <= s[key] <= 1:
            raise ValueError(f"{key} in your config is {s[key]!r}. Use a number from 0 to 1, such as {DEFAULTS[key]:.2f}.")
    if isinstance(s["min_failed_labels"], bool) or not isinstance(s["min_failed_labels"], int) or s["min_failed_labels"] < 1:
        raise ValueError(f"min_failed_labels in your config is {s['min_failed_labels']!r}. Use a whole number of 1 or more, such as 20.")
    return s


def highest_likely(misses: int, fails: int) -> float | None:
    """The highest true miss rate that still fits these counts (one-sided 95% Clopper-Pearson bound)."""
    if not fails:
        return None
    if misses >= fails:
        return 1.0
    low, high = misses / fails, 1.0
    for _ in range(50):
        mid = (low + high) / 2
        # Logs keep this working with thousands of labels, where the counts of combinations are too big for a float.
        chance = sum(exp(lgamma(fails + 1) - lgamma(i + 1) - lgamma(fails - i + 1) + i * log(mid) + (fails - i) * log1p(-mid))
                     for i in range(misses + 1))
        low, high = (mid, high) if chance > 0.05 else (low, mid)
    return low


def miss_text(c: dict[str, Any]) -> str:
    """The measured miss rate with the highest rate the labels can't rule out."""
    top = highest_likely(c["misses"], c["human_fails"])
    return "n/a" if top is None else f"{rate_text(c['misses'], c['human_fails'])}, could be up to {top:.0%}"


def who_decides(calib: list[dict[str, Any]] | None, severities: dict[str, str], s: dict[str, Any]) -> dict[str, dict[str, str]]:
    """For each criterion that can fail a case: does the judge decide, do people, or is it only reported?"""
    measured = {c["criterion"]: c for c in calib or []}
    out = {}
    for crit, sev in severities.items():
        if sev not in ("blocker", "major"):
            continue
        c = measured.get(crit)
        if not c or not c["human_fails"]:
            gaps = ["no replies that people failed to test it on"]
        else:
            gaps = [f"κ is {c['kappa']:.2f} and needs {s['min_kappa']:.2f}"] if c["kappa"] < s["min_kappa"] else []
            if sev == "blocker":
                if c["human_fails"] < s["min_failed_labels"]:
                    gaps.append(f"{c['human_fails']} failed labels and needs {s['min_failed_labels']}")
                if c["misses"] / c["human_fails"] > s["max_miss_rate"] + 1e-9:
                    gaps.append(f"it missed {rate_text(c['misses'], c['human_fails'])} and the ceiling is {s['max_miss_rate']:.0%}")
        out[crit] = {"severity": sev, "decides": "judge" if not gaps else "people" if sev == "blocker" else "no one yet",
                     "why": "; ".join(gaps)}
    return out


def load_grades(labels_path: str | Path | None) -> dict[tuple[str, str, str, str], dict[str, Any]]:
    """People's grades that name the exact reply they graded. When raters differ, the strictest grade counts."""
    return {(row["system"], row["case_id"], row["criterion"], row["reply_id"]): row
            for row in (people_grades(labels_path) if labels_path else [])
            if row.get("reply_id") and row["label"] in STRICTEST}


def settle(run: Run, decides: dict[str, dict[str, str]], grades: dict[tuple[str, str, str, str], dict[str, Any]]) -> list[dict[str, Any]]:
    """Put the grade that counts on each reply. Returns the replies that still need a person."""
    waiting = []
    for r in run.results:
        for crit, verdict in run.verdicts.get(r.case.id, {}).items():
            if crit not in decides:
                continue
            at = next((i for i, f in enumerate(r.findings) if f.layer == "judge" and f.check == crit), None)
            row = grades.get((run.system, r.case.id, crit, r.reply_id))
            if row:
                label = row["label"]
                sev = {"fail": decides[crit]["severity"], "partial": "minor"}.get(label, "info")
                said = f"A person graded this {label}." + (f" {row['note']}" if row.get("note") else "")
                found = Finding("judge", crit, sev, label in ("pass", "na"), said)
                if at is None:
                    r.findings.append(found)
                else:
                    r.findings[at] = found
            elif decides[crit]["decides"] != "judge" and verdict != "na":
                f = r.findings[at]
                if not f.passed and f.severity in ("blocker", "major"):
                    f.severity, f.message = "minor", f"Reported only, because the judge hasn't earned this criterion. {f.message}"
                if decides[crit]["decides"] == "people":
                    waiting.append({"system": run.system, "case_id": r.case.id, "criterion": crit, "label": "", "rater": "", "note": "",
                                    "reply_id": r.reply_id, "judge": verdict, "reply": r.trace.final_reply()})
    return sorted(waiting, key=lambda w: (w["criterion"], w["judge"] != "fail", w["case_id"]))


def waiting_reasons(waiting: list[dict[str, Any]], decides: dict[str, dict[str, str]]) -> list[str]:
    out = []
    for crit in dict.fromkeys(w["criterion"] for w in waiting):
        ids = [w["case_id"] for w in waiting if w["criterion"] == crit]
        shown = ", ".join(ids[:5]) + (f" and {len(ids) - 5} more" if len(ids) > 5 else "")
        out.append(f"{len(ids)} {'reply needs' if len(ids) == 1 else 'replies need'} a person's grade on {crit}: {shown}. "
                   f"The judge hasn't earned it yet ({decides[crit]['why']}).")
    return out


def apply_trust(run: Run, base: Run | None, labels_path: str | Path | None,
                cfg: dict[str, Any]) -> tuple[list[dict[str, Any]] | None, dict[str, dict[str, str]], list[dict[str, Any]]]:
    """Calibrate, then settle both runs by the same rule. Returns calibration, who decides, and the replies waiting on people."""
    keyed = {**(base.keyed_verdicts() if base else {}), **run.keyed_verdicts()}
    replies = {**(base.reply_ids() if base else {}), **run.reply_ids()}
    calib = calibrate(keyed, str(labels_path), replies) if labels_path else None
    s = trust_settings(cfg)
    if s is None or not run.verdicts:
        return calib, {}, []
    decides = who_decides(calib, run.severities, s)
    always_apply = {f'{r["id"]}.{c["id"]}' for r in load_rubrics(cfg["paths"]["rubrics"]) for c in r["criteria"] if not can_be_na(c)}
    grades = {k: row for k, row in load_grades(labels_path).items() if not (row["label"] == "na" and row["criterion"] in always_apply)}
    if base:
        settle(base, decides, grades)
    return calib, decides, settle(run, decides, grades)
