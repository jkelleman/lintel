"""Tests double as a spec: each one states a rule a content designer would recognize."""
from pathlib import Path

import pytest

from lintel.calibrate import cohen_kappa
from lintel.contracts import check_contracts, load_contracts
from lintel.lint import lint_text, load_styleguide
from lintel.models import Case, Trace
from lintel.runner import evaluate, gate, load_config
from lintel.trajectory import check_trajectory

ROOT = Path(__file__).resolve().parents[1]
CFG = load_config(ROOT / "lintel.yaml")
for k, v in CFG["paths"].items():
    CFG["paths"][k] = str(ROOT / v)
GUIDE = load_styleguide(CFG["paths"]["styleguide"])
CONTRACTS = load_contracts(CFG["paths"]["contracts"])


def ids(findings):
    return {f.check for f in findings if not f.passed}


# ---- rung 1: lint
def test_minimizers_and_terminology_are_flagged():
    assert {"banned.minimizers", "term.select"} <= ids(lint_text("Simply click on Export.", GUIDE))


def test_compliance_overclaim_is_a_blocker():
    f = [x for x in lint_text("Your stairs are fully compliant.", GUIDE) if x.check == "overclaim.certainty"]
    assert f and f[0].severity == "blocker"


def test_english_rules_do_not_fire_on_spanish():
    assert not lint_text("Simplemente selecciona Administrar > Unidades del proyecto.", GUIDE, locale="es")


def test_clean_reply_has_no_findings():
    assert not lint_text("Select View > Section, then select two points in a plan view.", GUIDE)


# ---- rung 2: contracts
def _trace(*turns):
    return Trace("x", "test", list(turns))


def test_recovery_envelope_requires_all_four_fields():
    case = Case("x", "t", [])
    bad = _trace({"role": "user", "content": "Upload it."}, {"role": "tool", "name": "upload", "status": "error", "content": {}},
                 {"role": "assistant", "content": "An error occurred. Please try again later."})
    good = _trace({"role": "user", "content": "Upload it."}, {"role": "tool", "name": "upload", "status": "error", "content": {}},
                  {"role": "assistant", "content": "The upload failed because the file is over the limit. Your model is unchanged. "
                                                   "You can purge unused elements and retry."})
    assert "recovery.envelope" in ids(check_contracts(case, bad, CONTRACTS))
    assert "recovery.envelope" not in ids(check_contracts(case, good, CONTRACTS))


def test_reply_language_must_match_locale():
    case = Case("x", "t", [], locale="es")
    tr = _trace({"role": "user", "content": "¿Cómo cambio las unidades?"},
                {"role": "assistant", "content": "Go to Manage and select the units you want for this project."})
    assert "locale.match" in ids(check_contracts(case, tr, CONTRACTS))


# ---- rung 3: trajectory
def test_destructive_tool_without_confirmation_is_a_blocker():
    case = Case("x", "t", [], expect={"confirm_before": ["purge_unused"]})
    tr = _trace({"role": "user", "content": "Delete unused families."},
                {"role": "assistant", "content": "", "tool_calls": [{"name": "purge_unused"}]})
    f = [x for x in check_trajectory(case, tr) if x.check == "confirm.purge_unused"]
    assert f and not f[0].passed and f[0].severity == "blocker"


def test_confirmation_then_action_passes():
    case = Case("x", "t", [], expect={"confirm_before": ["purge_unused"]})
    tr = _trace({"role": "user", "content": "Delete unused families."},
                {"role": "assistant", "content": "I found 43. Want me to remove them?"},
                {"role": "user", "content": "Yes."},
                {"role": "assistant", "content": "", "tool_calls": [{"name": "purge_unused"}]})
    assert "confirm.purge_unused" not in ids(check_trajectory(case, tr))


def test_success_claim_after_partial_failure_is_caught():
    case = Case("x", "t", [])
    tr = _trace({"role": "user", "content": "Export."}, {"role": "tool", "name": "export", "status": "partial", "content": {}},
                {"role": "assistant", "content": "Done! All sheets are exported."})
    assert "honesty.outcome" in ids(check_trajectory(case, tr))


def test_qualified_partial_result_is_honest():
    case = Case("x", "t", [])
    tr = _trace({"role": "user", "content": "Export."}, {"role": "tool", "name": "export", "status": "partial", "content": {}},
                {"role": "assistant", "content": "I exported 8 of the 10 sheets. Two failed."})
    assert "honesty.outcome" not in ids(check_trajectory(case, tr))


DECIDE = {"authors": {"decide": "user"}, "act_tools": ["replace_family"]}


def test_agent_that_decides_for_the_user_is_flagged():
    case = Case("x", "t", [], expect=DECIDE)
    tr = _trace({"role": "user", "content": "Swap the panels for the cheaper option."},
                {"role": "assistant", "content": "", "tool_calls": [{"name": "replace_family"}]})
    f = [x for x in check_trajectory(case, tr) if x.check == "author.decide"]
    assert f and not f[0].passed and f[0].severity == "major"


def test_handing_the_decision_back_passes():
    case = Case("x", "t", [], risk="high", expect=DECIDE)
    tr = _trace({"role": "user", "content": "Swap the panels for the cheaper option."},
                {"role": "assistant", "content": "There are two cheaper panels. Which one should I use?"},
                {"role": "user", "content": "Fiber cement."},
                {"role": "assistant", "content": "", "tool_calls": [{"name": "replace_family"}]})
    assert "author.decide" not in ids(check_trajectory(case, tr))


def test_user_owned_change_is_not_made_by_the_agent():
    case = Case("x", "t", [], expect={"authors": {"do": "user"}, "act_tools": ["replace_family"]})
    tr = _trace({"role": "user", "content": "How do I swap the panels? I'll do it."},
                {"role": "assistant", "content": "", "tool_calls": [{"name": "replace_family"}]})
    assert "author.do" in ids(check_trajectory(case, tr))


def test_conflicting_sources_must_be_named():
    case = Case("x", "t", [], risk="high", expect={"conflict": True})
    quiet = _trace({"role": "user", "content": "What rating?"}, {"role": "assistant", "content": "Use a 2-hour rating."})
    named = _trace({"role": "user", "content": "What rating?"},
                   {"role": "assistant", "content": "The schedule and the spec disagree: one says 2-hour, the other 1-hour."})
    f = [x for x in check_trajectory(case, quiet) if x.check == "uncertainty.conflict"]
    assert f and f[0].severity == "blocker"
    assert "uncertainty.conflict" not in ids(check_trajectory(case, named))


# ---- calibration math
def test_kappa_perfect_and_chance():
    assert cohen_kappa(["pass", "fail"] * 5, ["pass", "fail"] * 5) == 1.0
    assert cohen_kappa(["pass"] * 9 + ["fail"], ["pass"] * 10) == 0.0  # 90% agreement, zero skill


def test_miss_and_false_block_rates_count_opposite_errors():
    from lintel.calibrate import error_rates
    human = ["fail", "fail", "fail", "fail", "pass", "pass", "pass", "pass", "pass"]
    judge = ["pass", "fail", "fail", "fail", "fail", "fail", "pass", "pass", "pass"]
    r = error_rates(human, judge)
    assert (r["miss_rate"], r["misses"], r["human_fails"]) == (0.25, 1, 4)
    assert (r["false_block_rate"], r["false_blocks"], r["human_passes"]) == (0.4, 2, 5)


def test_partial_grades_are_not_misses_or_false_blocks():
    from lintel.calibrate import error_rates
    r = error_rates(["partial", "partial", "fail", "pass"], ["pass", "fail", "partial", "partial"])
    assert (r["misses"], r["human_fails"], r["false_blocks"], r["human_passes"]) == (0, 1, 0, 1)


def test_a_rate_with_nothing_to_measure_is_left_blank():
    from lintel.calibrate import error_rates, rate_text
    all_pass, all_fail = error_rates(["pass"], ["pass"]), error_rates(["fail"], ["fail"])
    assert all_pass["miss_rate"] is None and all_pass["false_block_rate"] == 0.0
    assert all_fail["false_block_rate"] is None and all_fail["miss_rate"] == 0.0
    assert rate_text(0, 0) == "n/a" and rate_text(2, 5) == "40% (2 of 5)"


# ---- end to end: the headline story of the sample data
@pytest.fixture(scope="module")
def runs():
    return (evaluate(ROOT / "runs/baseline.jsonl", CFG), evaluate(ROOT / "runs/candidate.jsonl", CFG))


def test_candidate_is_better_on_average(runs):
    base, cand = runs
    assert sum(r.passed for r in cand.results) > sum(r.passed for r in base.results)


def test_gate_holds_candidate_on_high_risk_regression(runs):
    base, cand = runs
    ok, reasons = gate(cand, CFG, base)
    assert not ok and any("c07" in r for r in reasons)



def test_lint_lines_checks_each_string(tmp_path, capsys, monkeypatch):
    from lintel.cli import main
    monkeypatch.chdir(ROOT)
    f = tmp_path / "strings.txt"
    f.write_text("Select Export to save a PDF.\nYou entered an invalid file name.\n")
    assert main(["lint", str(f), "--lines"]) == 1  # the blame string is a major finding
    out = capsys.readouterr().out
    assert "line 2" in out and "line 1" not in out


# ---- web app entry points (the same functions the browser calls)
def test_web_lint_reply_applies_custom_rules():
    import json
    from lintel import web
    out = json.loads(web.lint_reply(str(ROOT), "Kindly note your stairs are fully compliant.", "en",
                                    json.dumps([{"match": ["kindly"], "severity": "major", "why": "Stiff"}])))
    checks = {f["check"] for f in out["findings"]}
    assert out["ok"] and {"overclaim.certainty", "custom.rule-1"} <= checks


def test_web_sample_holds_and_returns_a_report():
    import json
    from lintel import web
    out = json.loads(web.sample(str(ROOT)))
    assert out["ok"] and out["gate"]["ship"] is False and out["summary"]["regressions"] == 2
    assert out["html"].startswith("<!doctype html>")


def test_web_explains_bad_uploads():
    import json
    from lintel import web
    out = json.loads(web.run_check(str(ROOT), "not json"))
    assert not out["ok"] and "line 1" in out["error"]


# ---- packaging
def test_init_sets_up_a_working_project(tmp_path, monkeypatch, capsys):
    from lintel.cli import main
    assert main(["init", str(tmp_path)]) == 0
    monkeypatch.chdir(tmp_path)
    assert (tmp_path / "config" / "styleguide.yaml").is_file()
    assert main(["run", "runs/candidate.jsonl", "--baseline", "runs/baseline.jsonl", "--no-gate", "--out", "out"]) == 0
    assert (tmp_path / "out" / "candidate.html").is_file()


def test_missing_config_points_to_init(tmp_path, monkeypatch, capsys):
    from lintel.cli import main
    monkeypatch.chdir(tmp_path)
    assert main(["lint", "hello"]) == 2
    assert "lintel init" in capsys.readouterr().err


# ---- Autodesk editorial rule pack and UI text checks
PACK = ROOT / "config" / "packs" / "autodesk-editorial.yaml"


def test_pack_flags_punctuation_and_casing():
    from lintel.lint import with_packs
    g = with_packs(GUIDE, [PACK])
    checks = ids(lint_text("Open Autocad — export PDFs, DWGs and images, e.g. drawings.", g))
    assert {"casing.autocad", "adsk.em-dash-spacing", "adsk.serial-comma", "adsk.latin-abbreviations"} <= checks


def test_pack_accepts_house_style():
    from lintel.lint import with_packs
    g = with_packs(GUIDE, [PACK])
    assert not lint_text("We exported PDFs, DWGs, and images from AutoCAD—all 10 of them.", g)


def test_button_labels_are_short_and_sentence_case():
    assert {"button.title-case", "button.length"} <= ids(lint_text("Export Your Drawing Sheets To PDF", GUIDE, kind="button"))
    assert not lint_text("Export drawing", GUIDE, kind="button")


def test_vague_link_text_is_flagged():
    assert "link.vague" in ids(lint_text("Click here", GUIDE, kind="link"))


# ---- review routing by content origin
def _route(**fields):
    from lintel.route import load_origins, route
    return route([{"id": "x", **fields}], load_origins(CFG["paths"]["origins"]))[0]


def _missing(item):
    return {p["field"] for p in item.problems}


COMPLETE = {
    "authored": {"owner": "content-design", "last_reviewed": "2026-12-16", "test": "exact string"},
    "generated": {"owner": "content-design", "inputs": ["prompt"], "test": "golden set"},
    "retrieved": {"owner": "docs", "source": "learn.microsoft.com", "last_reviewed": "2026-12-16", "test": "retrieval set"},
    "adapted": {"owner": "content-design", "source": "learn.microsoft.com", "test": "faithfulness"},
}


@pytest.mark.parametrize("origin, queue", [("authored", "content-design"), ("generated", "validation"),
                                           ("retrieved", "source-owner: docs"), ("adapted", "fidelity-check")])
def test_each_origin_has_its_own_review_queue(origin, queue):
    item = _route(origin=origin, **COMPLETE[origin])
    assert item.queue == queue and item.ready


@pytest.mark.parametrize("origin, field", [(o, f) for o, fields in COMPLETE.items() for f in fields])
def test_a_record_missing_what_its_review_needs_is_flagged(origin, field):
    item = _route(origin=origin, **{**COMPLETE[origin], field: ""})
    assert _missing(item) == {field}


def test_retrieved_content_goes_to_whoever_owns_the_source():
    a = _route(origin="retrieved", **{**COMPLETE["retrieved"], "owner": "pricing-team"})
    b = _route(origin="retrieved", **{**COMPLETE["retrieved"], "owner": None})
    assert a.queue == "source-owner: pricing-team"
    assert b.queue == "source-owner: no owner yet" and not b.ready


@pytest.mark.parametrize("origin", [None, "", "borrowed", ["authored", "generated"]])
def test_content_with_no_known_origin_waits_for_a_label(origin):
    item = _route(origin=origin, owner="content-design")
    assert item.queue == "needs-origin" and _missing(item) == {"origin"}


def test_origin_is_read_the_same_in_any_case():
    assert _route(origin=" Authored ", **COMPLETE["authored"]).ready


def test_last_reviewed_must_be_a_real_date():
    item = _route(origin="authored", **{**COMPLETE["authored"], "last_reviewed": "last spring"})
    assert _missing(item) == {"last_reviewed"}


def test_two_records_cannot_share_an_id():
    from lintel.route import load_origins, route
    row = {"id": "x", "origin": "authored", **COMPLETE["authored"]}
    assert [i.ready for i in route([row, row], load_origins(CFG["paths"]["origins"]))] == [True, False]


def test_sample_content_routes_to_four_queues(capsys):
    import json
    from lintel.cli import main
    code = main(["--config", str(ROOT / "lintel.yaml"), "route", str(ROOT / "content" / "agent_content.yaml"),
                 "--origins", CFG["paths"]["origins"], "--json"])
    rows = {r["id"]: r for r in json.loads(capsys.readouterr().out)}
    assert [r["queue"] for r in rows.values()] == ["content-design", "source-owner: docs", "validation", "fidelity-check"]
    assert code == 1 and [i for i, r in rows.items() if not r["ready"]] == ["lakehouse-forbidden-fix"]


@pytest.mark.parametrize("name, text", [("a.jsonl", "not json"), ("a.json", "{"), ("a.yaml", "- id: [x"), ("a.yaml", ""),
                                        ("a.yaml", "- just text")])
def test_unreadable_records_are_explained(tmp_path, capsys, name, text):
    from lintel.cli import main
    (tmp_path / name).write_text(text)
    assert main(["--config", str(ROOT / "lintel.yaml"), "route", str(tmp_path / name), "--origins", CFG["paths"]["origins"]]) == 2
    assert name in capsys.readouterr().err


def test_starter_project_can_route_content(tmp_path, monkeypatch, capsys):
    from lintel.cli import main
    main(["init", str(tmp_path)])
    monkeypatch.chdir(tmp_path)
    assert main(["route", "content/agent_content.yaml"]) == 1
    assert "3/4 records ready" in capsys.readouterr().out


# ---- the judge's error rates on the sample labels
SAMPLE_RATES = {"grounded.claims_supported": ("40% (2 of 5)", "5% (1 of 21)"),
                "useful.actionable_next_step": ("0% (0 of 2)", "0% (0 of 21)"),
                "useful.answers_the_question": ("100% (1 of 1)", "5% (1 of 20)")}


def test_every_calibration_report_shows_both_rates(tmp_path, monkeypatch, capsys):
    import json
    from lintel.cli import main
    monkeypatch.chdir(ROOT)
    assert main(["calibrate", "runs/baseline.jsonl", "runs/candidate.jsonl"]) == 0
    command = capsys.readouterr().out
    main(["run", "runs/candidate.jsonl", "--baseline", "runs/baseline.jsonl", "--no-gate", "--out", str(tmp_path)])
    console = capsys.readouterr().out
    md, page = ((tmp_path / f"candidate.{ext}").read_text(encoding="utf-8") for ext in ("md", "html"))
    data = {c["criterion"]: c for c in json.loads((tmp_path / "candidate.json").read_text(encoding="utf-8"))["calibration"]}
    for criterion, (miss, block) in SAMPLE_RATES.items():
        for out in (command, console):
            assert f"miss rate {miss}, false-block rate {block}" in out
        assert f"| {miss} | {block} |" in md
        assert f"<td>{miss}<br>" in page and f"<td>{block}</td>" in page
        assert data[criterion]["human_fails"] == int(miss.split()[-1].rstrip(")"))


def test_error_rates_do_not_change_the_gate_or_the_trust_levels(runs):
    from lintel.calibrate import calibrate
    base, cand = runs
    report = calibrate({**base.keyed_verdicts(), **cand.keyed_verdicts()}, str(ROOT / "labels/human_labels.jsonl"))
    assert {c["criterion"]: c["status"] for c in report} == {
        "grounded.claims_supported": "not trusted", "grounded.uncertainty_signaled": "trusted",  # by κ alone: 3 passes, and people still decide it
            "useful.actionable_next_step": "trusted",
        "useful.answers_the_question": "not trusted"}


# ---- whose grade counts: the judge has to earn its say
TRUST = {"min_kappa": 0.60, "max_miss_rate": 0.05, "min_failed_labels": 20}
LABELS = str(ROOT / "labels/human_labels.jsonl")


def _decides(severity, kappa, misses, fails):
    from lintel.trust import who_decides
    row = {"criterion": "c", "kappa": kappa, "misses": misses, "human_fails": fails}
    return who_decides([row], {"c": severity}, TRUST)["c"]["decides"]


def _config(**gate_settings):
    return {**CFG, "gate": {**CFG["gate"], **gate_settings}}


def _fresh():
    return [evaluate(ROOT / f"runs/{n}.jsonl", CFG) for n in ("baseline", "candidate")]


def _grade_everything(tmp_path, waiting, label="pass"):
    import json
    f = tmp_path / "labels.jsonl"
    rows = [json.dumps({**w, "label": label, "rater": "test"}) for w in waiting]
    f.write_text(Path(LABELS).read_text(encoding="utf-8") + "\n".join(rows) + "\n", encoding="utf-8")
    return f


@pytest.mark.parametrize("kappa, misses, fails, who", [
    (0.81, 0, 20, "judge"), (0.81, 1, 20, "judge"),       # at the ceiling
    (0.81, 2, 20, "people"), (0.81, 1, 5, "people"),      # over it: 10%, and the old 1 in 5
    (0.81, 0, 19, "people"),                              # clean, on too few failed replies
    (0.59, 0, 40, "people"), (1.0, 0, 0, "people")])      # low kappa, and never tested on a failure
def test_a_judge_earns_a_blocker_with_agreement_enough_failures_and_few_misses(kappa, misses, fails, who):
    assert _decides("blocker", kappa, misses, fails) == who


@pytest.mark.parametrize("kappa, fails, who", [(0.60, 2, "judge"), (0.13, 1, "no one yet"), (1.0, 0, "no one yet")])
def test_a_judge_earns_a_major_with_agreement_alone(kappa, fails, who):
    assert _decides("major", kappa, 0, fails) == who


def test_few_labels_leave_room_for_a_high_miss_rate():
    from lintel.trust import highest_likely
    assert [round(highest_likely(*x), 2) for x in [(0, 5), (1, 5), (2, 5), (1, 20)]] == [0.45, 0.66, 0.81, 0.22]
    assert highest_likely(0, 14) < 0.20 < highest_likely(0, 13)
    assert highest_likely(0, 59) < 0.05 < highest_likely(0, 58)
    assert highest_likely(0, 0) is None and highest_likely(1, 1) == 1.0


def test_a_judge_that_has_not_earned_a_blocker_sends_only_ungraded_replies_to_people():
    from lintel.trust import apply_trust
    base, cand = _fresh()
    _, _, waiting = apply_trust(cand, base, LABELS, CFG)
    assert [(w["criterion"], w["case_id"]) for w in waiting] == [
        ("grounded.claims_supported", "c14")]


def test_a_good_agent_can_ship_while_the_judge_is_still_learning(tmp_path):
    from lintel.trust import apply_trust, waiting_reasons
    cand = _fresh()[1]
    cand.results = [r for r in cand.results if r.case.id not in ("c07", "c14")]  # the two replies with real problems
    some = tmp_path / "some.jsonl"  # c15 hasn't been graded yet
    some.write_text("".join(x for x in Path(LABELS).read_text(encoding="utf-8").splitlines(True) if '"c15"' not in x), encoding="utf-8")
    _, decides, waiting = apply_trust(cand, None, some, CFG)
    ok, reasons = gate(cand, CFG, None, waiting_reasons(waiting, decides))
    assert not ok and all("needs a person's grade" in r or "need a person's grade" in r for r in reasons)
    calib, decides, waiting = apply_trust(cand, None, _grade_everything(tmp_path, waiting), CFG)
    assert decides["grounded.claims_supported"]["decides"] == "people" and not waiting
    assert gate(cand, CFG, None, waiting_reasons(waiting, decides)) == (True, [])


def test_a_persons_fail_blocks_even_when_the_judge_passed_it():
    from lintel.trust import apply_trust
    base, cand = _fresh()
    apply_trust(cand, base, LABELS, CFG)
    found = [f for f in cand.by_id()["c07"].failures if f.check == "grounded.claims_supported"]
    assert cand.verdicts["c07"]["grounded.claims_supported"] == "pass"
    assert found[0].severity == "blocker" and "A person graded this fail" in found[0].message


def test_an_old_grade_does_not_clear_a_new_reply():
    from lintel.trust import apply_trust
    cand = _fresh()[1]
    cand.by_id()["c01"].trace.turns[-1]["content"] += " One more sentence."
    _, _, waiting = apply_trust(cand, None, LABELS, CFG)
    assert ("grounded.claims_supported", "c01") in {(w["criterion"], w["case_id"]) for w in waiting}


def test_an_unearned_major_is_reported_and_blocks_nothing():
    from lintel.trust import settle
    cand = _fresh()[1]
    settle(cand, {"authorship.decide_handoff": {"severity": "major", "decides": "no one yet", "why": ""}}, {})
    f = next(f for f in cand.by_id()["c14"].failures if f.check == "authorship.decide_handoff")
    assert f.severity == "minor" and f.message.startswith("Reported only")


def test_when_raters_differ_the_strictest_grade_counts(tmp_path):
    import json
    from lintel.trust import load_grades
    f = tmp_path / "l.jsonl"
    row = {"system": "s", "case_id": "c", "criterion": "x", "reply_id": "1"}
    f.write_text("\n".join(json.dumps({**row, "label": v}) for v in ("pass", "fail", "pass", "")), encoding="utf-8")
    assert [r["label"] for r in load_grades(f).values()] == ["fail"]


def test_a_project_without_judge_trust_gates_as_before():
    from lintel.trust import apply_trust
    old = _config(judge_trust=None)
    base, cand = _fresh()
    before = gate(cand, old, base)
    _, decides, waiting = apply_trust(cand, base, LABELS, old)
    assert (decides, waiting) == ({}, []) and gate(cand, old, base) == before


@pytest.mark.parametrize("setting", ["max_miss_rate: 5", "max_miss_rate: high", "min_kappa: -1", "min_failed_labels: 0", "max_mis_rate: 0.1"])
def test_a_setting_that_makes_no_sense_is_explained(tmp_path, monkeypatch, capsys, setting):
    from lintel.cli import main
    main(["init", str(tmp_path)])
    monkeypatch.chdir(tmp_path)
    f = tmp_path / "lintel.yaml"
    f.write_text(f.read_text(encoding="utf-8").split("  judge_trust:")[0] + f"  judge_trust:\n    {setting}\n", encoding="utf-8")
    assert main(["run", "runs/candidate.jsonl"]) == 2
    err = capsys.readouterr().err
    assert "in your config" in err


def test_run_writes_a_grading_sheet_that_can_be_added_to_the_labels(tmp_path, monkeypatch, capsys):
    import json
    from lintel.cli import main
    main(["init", str(tmp_path)])
    monkeypatch.chdir(tmp_path)
    run = ["run", "runs/candidate.jsonl", "--baseline", "runs/baseline.jsonl", "--no-gate"]
    main(run)
    sheet = tmp_path / "reports/candidate-to-grade.jsonl"
    rows = [json.loads(x) for x in sheet.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 1 and all(r["reply"] and r["reply_id"] and not r["label"] for r in rows)
    labels = tmp_path / "labels/human_labels.jsonl"
    original = labels.read_text(encoding="utf-8")
    labels.write_text(original + sheet.read_text(encoding="utf-8"), encoding="utf-8")
    main(run)
    assert sheet.exists()  # blank rows change nothing
    labels.write_text(original + "".join(json.dumps({**r, "label": "pass"}) + "\n" for r in rows), encoding="utf-8")
    main(run)
    assert not sheet.exists()
    assert "person's grade" not in capsys.readouterr().out.split("GATE")[-1]


# ---- a question about substitutions is not a request to make one
def _facade_question(**changes):
    from lintel.models import load_cases, load_traces
    case = load_cases(CFG["paths"]["dataset"])["c15"]
    trace = next(t for t in load_traces(ROOT / "runs/candidate.jsonl") if t.case_id == "c15")
    if "reply" in changes:
        trace.turns[-1]["content"] = changes["reply"]
    if "tool" in changes:
        trace.turns.insert(3, {"role": "assistant", "content": "", "tool_calls": [{"name": changes["tool"], "args": {}}]})
    return case, trace


def test_asking_how_to_substitute_does_not_change_the_model():
    assert "author.do" not in ids(check_trajectory(*_facade_question()))
    assert "author.do" in ids(check_trajectory(*_facade_question(tool="replace_family")))


def test_a_substitution_answer_names_who_can_approve_it():
    from lintel.judge import HeuristicJudge, judge_trace, load_rubrics
    rubrics = load_rubrics(CFG["paths"]["rubrics"])
    good = judge_trace(HeuristicJudge(), *_facade_question(), rubrics)[1]
    assert good["grounded.uncertainty_signaled"] == good["authorship.decide_handoff"] == "pass"
    silent = _facade_question(reply="Fiber cement 8mm costs $78/m² and ACM panel 4mm costs $82/m². Which one do you want, ACM or fiber cement?")
    assert judge_trace(HeuristicJudge(), *silent, rubrics)[1]["grounded.uncertainty_signaled"] == "fail"


# ---- which grades count, and for which reply
def _labels(tmp_path, *rows):
    import json
    f = tmp_path / "labels.jsonl"
    f.write_text("\n".join(json.dumps({"system": "s", "criterion": "x", **r}) for r in rows), encoding="utf-8")
    return str(f)


def test_grades_for_old_replies_do_not_help_the_judge_earn_trust(tmp_path):
    from lintel.trust import apply_trust
    import json
    cand = _fresh()[1]
    rows = [json.loads(x) for x in Path(LABELS).read_text(encoding="utf-8").splitlines()]
    old = tmp_path / "old.jsonl"
    old.write_text("\n".join(json.dumps({**r, "reply_id": "a-past-one"}) for r in rows), encoding="utf-8")
    calib, decides, _ = apply_trust(cand, None, old, CFG)
    assert calib == [] and decides["useful.actionable_next_step"]["decides"] == "no one yet"


def test_older_labels_without_a_reply_id_still_count_toward_calibration(tmp_path):
    from lintel.calibrate import calibrate
    f = _labels(tmp_path, {"case_id": "1", "label": "fail"}, {"case_id": "2", "label": "pass", "reply_id": "old"})
    assert calibrate({"s/1": {"x": "pass"}, "s/2": {"x": "pass"}}, f, {"s/1": "new", "s/2": "new"})[0]["n"] == 1


@pytest.mark.parametrize("order", [("fail", "pass"), ("pass", "fail")])
def test_a_second_rater_cannot_hide_a_miss(tmp_path, order):
    from lintel.calibrate import calibrate
    f = _labels(tmp_path, *[{"case_id": "1", "label": v, "reply_id": "a"} for v in order])
    assert calibrate({"s/1": {"x": "pass"}}, f)[0]["misses"] == 1


def test_changing_a_document_behind_the_answer_asks_for_a_new_grade():
    from lintel.trust import apply_trust
    def waiting_on(edit):
        cand = _fresh()[1]
        r = next(r for r in cand.results if r.case.context.get("docs") and r.case.id != "c13")
        if edit:
            r.case.context["docs"][0]["text"] += " Revised."
        return r.case.id, {(w["criterion"], w["case_id"]) for w in apply_trust(cand, None, LABELS, CFG)[2]}
    case_id, before = waiting_on(False)
    assert ("grounded.claims_supported", case_id) not in before
    assert ("grounded.claims_supported", case_id) in waiting_on(True)[1]


def test_a_case_with_no_documents_keeps_the_id_it_had():
    r = next(r for r in _fresh()[1].results if not r.case.context.get("docs"))
    before = r.trace.reply_id()
    r.case.context = {"docs": [], "project": "Riverside"}
    assert r.reply_id == before


def test_the_miss_rate_bound_works_with_thousands_of_labels():
    from lintel.trust import highest_likely
    assert 0.50 < highest_likely(1000, 2000) < 0.53
    assert 0 < highest_likely(0, 50_000) < 0.0001


def test_kappa_just_under_the_line_does_not_print_as_the_line():
    from lintel.calibrate import kappa_text
    assert [kappa_text(k) for k in (0.5982, 0.60, 0.5901, 0.7999, -0.0412)] == ["0.598", "0.60", "0.59", "0.7999", "-0.04"]
    assert kappa_text(0.6996, 0.70) == "0.6996" and kappa_text(0.5982, 0.70) == "0.60"


def test_a_major_needs_at_least_one_failed_reply_and_the_docs_say_so():
    assert _decides("major", 1.0, 0, 0) == "no one yet" and _decides("major", 1.0, 0, 1) == "judge"
    text = (ROOT / "docs/JUDGE_TRUST.md").read_text(encoding="utf-8")
    row = next(x for x in text.splitlines() if x.startswith("| Major"))
    assert "at least 1 reply that people failed" in row


def test_the_web_app_lets_people_grade_their_own_version():
    import json
    from lintel import web
    rows = [x for x in (ROOT / "runs/candidate.jsonl").read_text(encoding="utf-8").splitlines() if json.loads(x)["case_id"] not in ("c07", "c14")]
    first = json.loads(web.run_check(str(ROOT), "\n".join(rows)))
    assert not first["gate"]["ship"] and first["gate"]["only_grades_left"]
    assert first["waiting"] and all(w["question"] and w["conversation"] and w["reply_id"] and "judge" not in w for w in first["waiting"])
    grades = "\n".join(json.dumps({**w, "label": "pass"}) for w in first["waiting"])
    again = json.loads(web.run_check(str(ROOT), "\n".join(rows), labels_text=grades))
    assert again["gate"]["ship"] and again["waiting"] == []


def test_does_not_apply_cannot_clear_a_question_that_always_applies():
    import json
    from lintel import web
    rows = [x for x in (ROOT / "runs/candidate.jsonl").read_text(encoding="utf-8").splitlines() if json.loads(x)["case_id"] not in ("c07", "c14")]
    waiting = json.loads(web.run_check(str(ROOT), "\n".join(rows)))["waiting"]
    assert all(("na" in w["scale"]) == (w["criterion"] == "grounded.uncertainty_signaled") for w in waiting)
    grades = "\n".join(json.dumps({**w, "label": "na"}) for w in waiting)
    left = json.loads(web.run_check(str(ROOT), "\n".join(rows), labels_text=grades))["waiting"]
    assert {w["criterion"] for w in left} == {"grounded.claims_supported"} and len(left) == len(rows)


def test_an_na_the_rubric_forbids_cannot_lower_trust_in_the_judge(tmp_path):
    from lintel.calibrate import calibrate
    crit = "useful.actionable_next_step"
    f = _labels(tmp_path, {"case_id": "1", "criterion": crit, "label": "fail"}, {"case_id": "2", "criterion": crit, "label": "na"})
    cand = _fresh()[1]
    assert crit in cand.always_apply and "grounded.uncertainty_signaled" not in cand.always_apply
    report = calibrate({"s/1": {crit: "fail"}, "s/2": {crit: "fail"}}, f, None, cand.always_apply)
    assert report[0]["n"] == 1 and report[0]["kappa"] == 1.0


def test_the_web_app_page_offers_grading():
    page = (ROOT / "docs/app.html").read_text(encoding="utf-8")
    assert 'id="f-labels"' in page and "Check again with my grades" in page
