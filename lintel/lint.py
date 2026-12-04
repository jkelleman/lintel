"""Rung 1: the prose linter. Where this project started.

Fast, free, deterministic. Runs on every assistant message, every commit.
If a rule can be written as a word list or a count, it belongs here.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .data import load_data
from .models import Finding
from .text import fk_grade, sentences, words

_PASSIVE = re.compile(r"\b(?:was|were|been|being|is|are|be)\s+\w+(?:ed|en)\s+by\b", re.I)


def load_styleguide(path: str | Path) -> dict[str, Any]:
    return load_data(path)


def with_packs(guide: dict[str, Any], pack_paths: list[str | Path]) -> dict[str, Any]:
    """Add rule packs (extra phrase rules) to a style guide."""
    phrases = list(guide.get("phrases", []))
    casing = list(guide.get("casing", []))
    for p in pack_paths:
        pack = load_data(p)
        phrases += pack.get("phrases", [])
        casing += pack.get("casing", [])
    return {**guide, "phrases": phrases, "casing": casing}


def _applies(rule: dict[str, Any], locale: str) -> bool:
    locales = rule.get("locales")
    return not locales or locale in locales


def _find_phrase(text: str, phrase: str) -> str | None:
    m = re.search(rf"(?<![\w']){re.escape(phrase)}(?![\w'])", text, flags=re.I)
    return m.group(0) if m else None


KINDS = ("reply", "button", "heading", "link")
VAGUE_LINKS = {"learn more", "click here", "read more", "here", "more", "more info", "details", "this link", "link"}


def _casing(text: str, guide: dict[str, Any], turn: int | None) -> list[Finding]:
    """Exact product and feature names: AutoCAD, Civil 3D, ViewCube."""
    out = []
    for rule in guide.get("casing", []):
        name = rule["name"]
        loose = r"\s?".join(re.escape(part) for part in re.findall(r"[A-Za-z]+|\d+", name))
        for m in re.finditer(rf"(?<![\w-]){loose}(?![\w-])", text, flags=re.I):
            if m.group(0) != name:
                out.append(Finding("lint", rule.get("id", "casing." + name.lower().replace(" ", "-")), rule.get("severity", "minor"),
                                   False, rule.get("why", f"Write the name exactly as {name}."), evidence=m.group(0), turn=turn,
                                   suggestion=f'Write "{name}".'))
                break
    return out


def _ui_kind(text: str, kind: str, turn: int | None) -> list[Finding]:
    """Checks for short UI strings: buttons, headings and link text."""
    out = []
    t = text.strip()
    ws = t.split()
    caps = [w for w in ws if len(w) > 3 and w.isalpha() and w.isupper()]
    if caps:
        out.append(Finding("lint", f"{kind}.all-caps", "minor", False, "All caps is harder to read and sounds like shouting.",
                           evidence=caps[0], turn=turn, suggestion="Use sentence case."))
    elif len(ws) >= 2 and all(w[:1].isupper() for w in ws[1:] if w[:1].isalpha() and len(w) > 3):
        out.append(Finding("lint", f"{kind}.title-case", "minor", False, "Sentence case reads more naturally and is easier to translate.",
                           evidence=t, turn=turn, suggestion=f'Try "{" ".join([ws[0]] + [w if w.isupper() else w.lower() for w in ws[1:]]).rstrip(".")}". Keep product names capitalized.'))
    if kind == "button" and len(ws) > 3:
        out.append(Finding("lint", "button.length", "major", False, "Button and action labels work best at 1 to 3 words, so people can scan them.",
                           evidence=f"{len(ws)} words", turn=turn, suggestion="Start with a verb and name the result, as in \"Export drawing\"."))
    if kind == "heading":
        if t.endswith(".") and t.count(". ") == 0:
            out.append(Finding("lint", "heading.end-punctuation", "minor", False, "A one-sentence heading doesn't need a period.",
                               evidence=ws[-1], turn=turn, suggestion="Remove the period."))
    if kind == "link" and t.lower().rstrip(".") in VAGUE_LINKS:
        out.append(Finding("lint", "link.vague", "major", False,
                           "Link text should say where it goes. Screen reader users often hear links out of context (WCAG 2.4.4).",
                           evidence=t, turn=turn, suggestion='Name the destination, as in "View render settings".'))
    return out


def lint_text(text: str, guide: dict[str, Any], locale: str = "en", turn: int | None = None,
              kind: str = "reply") -> list[Finding]:
    """Return only failures. Lint is noisy by nature; passes add nothing to a report."""
    out: list[Finding] = []
    if kind != "reply":
        out += _ui_kind(text, kind, turn)
    out += _casing(text, guide, turn)

    for rule in guide.get("phrases", []):
        if not _applies(rule, locale):
            continue
        hit = None
        if rule.get("pattern"):
            # Pattern rules catch punctuation, such as spaced em dashes or a missing serial comma.
            m = re.search(rule["pattern"], text)
            hit = m.group(0).strip() if m else None
        for phrase in rule.get("match", []):
            if hit:
                break
            hit = _find_phrase(text, phrase)
        if hit:
            out.append(Finding("lint", rule["id"], rule["severity"], False,
                               rule["why"], evidence=hit, turn=turn, suggestion=rule.get("suggest", "")))

    for rule in guide.get("terminology", []):
        if not _applies(rule, locale):
            continue
        for bad in rule["avoid"]:
            hit = _find_phrase(text, bad)
            if hit:
                out.append(Finding("lint", rule["id"], rule["severity"], False, rule["why"],
                                   evidence=hit, turn=turn, suggestion=f'Use "{rule["preferred"]}".'))
                break

    s = guide.get("structure", {}) if kind == "reply" else {k: v for k, v in guide.get("structure", {}).items()
                                                            if k in ("max_exclamations",)}
    total_words = len(words(text))
    if total_words > s.get("max_reply_words", 10_000):
        out.append(Finding("lint", "structure.reply-length", "major", False,
                           "Reply is long enough to bury the action the user needs.",
                           evidence=f"{total_words} words (limit {s['max_reply_words']})", turn=turn,
                           suggestion="Lead with the answer or the action. Move detail behind a link."))

    limit = s.get("max_sentence_words")
    if limit:
        for sent in sentences(text):
            n = len(words(sent))
            if n > limit:
                out.append(Finding("lint", "structure.sentence-length", "minor", False,
                                   "Long sentences are harder to scan mid-task.",
                                   evidence=sent[:120] + ("…" if len(sent) > 120 else ""), turn=turn,
                                   suggestion=f"Split it. {n} words, limit {limit}."))
                break  # one per message is enough signal

    if text.count("!") > s.get("max_exclamations", 99):
        out.append(Finding("lint", "structure.exclamations", "minor", False,
                           "Exclamation points read as hype in a professional tool.",
                           evidence=f'{text.count("!")} found', turn=turn))

    if locale == "en" and s.get("max_fk_grade") and total_words >= 12:
        grade = fk_grade(text)
        if grade > s["max_fk_grade"]:
            out.append(Finding("lint", "structure.reading-grade", "minor", False,
                               "Reading level is higher than the target for in-product help.",
                               evidence=f"grade {grade} (target ≤ {s['max_fk_grade']})", turn=turn))

    if locale == "en" and s.get("passive_voice"):
        m = _PASSIVE.search(text)
        if m:
            out.append(Finding("lint", "structure.passive-voice", s["passive_voice"], False,
                               "Passive voice can hide who did what: the agent or the user.",
                               evidence=m.group(0), turn=turn))
    return out
