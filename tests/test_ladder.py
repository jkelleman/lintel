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
SAMPLE_RATES = {"grounded.claims_supported": ("40% (2 of 5)", "5% (1 of 19)"),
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
        assert f"<td>{miss}<br>" in page and "over the ceiling" in page and f"<td>{block}</td>" in page
        assert data[criterion]["human_fails"] == int(miss.split()[-1].rstrip(")"))


def test_error_rates_do_not_change_the_gate_or_the_trust_levels(runs):
    from lintel.calibrate import calibrate
    base, cand = runs
    report = calibrate({**base.keyed_verdicts(), **cand.keyed_verdicts()}, str(ROOT / "labels/human_labels.jsonl"))
    assert {c["criterion"]: c["status"] for c in report} == {
        "grounded.claims_supported": "not trusted", "useful.actionable_next_step": "trusted",
        "useful.answers_the_question": "not trusted"}


# ---- the ceiling on the miss rate
def _ceiling(misses, fails, severity="blocker", **settings):
    from lintel.calibrate import check_ceiling
    row = {"criterion": "c", "misses": misses, "human_fails": fails}
    return check_ceiling([row], {"c": severity}, {"gate": {"max_miss_rate": 0.20, "min_failed_labels": 5, **settings}})[0]


@pytest.mark.parametrize("misses, fails, result", [(0, 5, "within"), (1, 5, "within"), (2, 5, "over"), (4, 20, "within"), (5, 20, "over")])
def test_a_judge_over_the_ceiling_is_caught_and_one_at_the_ceiling_is_not(misses, fails, result):
    assert _ceiling(misses, fails)["ceiling"]["result"] == result


def test_too_few_failed_labels_are_reported_as_not_checked():
    assert _ceiling(1, 1)["ceiling"]["result"] == "not checked, too few failed labels"
    assert _ceiling(0, 0, min_failed_labels=0)["ceiling"]["result"] == "not checked, too few failed labels"


def test_the_ceiling_only_covers_criteria_that_can_fail_a_case():
    assert _ceiling(5, 5, "major")["ceiling"]["result"] == "over"
    assert _ceiling(5, 5, "minor")["ceiling"]["result"] == "not checked, can't fail a case"


def test_a_project_with_no_ceiling_gates_as_before(runs):
    from lintel.calibrate import calibrate, check_ceiling
    from lintel.runner import ceiling_note
    base, cand = runs
    old = {**CFG, "gate": {k: v for k, v in CFG["gate"].items() if k not in ("max_miss_rate", "min_failed_labels")}}
    calib = check_ceiling(calibrate({**base.keyed_verdicts(), **cand.keyed_verdicts()}, str(ROOT / "labels/human_labels.jsonl")),
                          cand.severities, old)
    assert all("ceiling" not in c for c in calib)
    assert gate(cand, old, base, calib) == gate(cand, old, base)
    assert ceiling_note(old, None) == ""


def test_the_ceiling_alone_can_hold_a_release(runs):
    from lintel.calibrate import calibrate, check_ceiling
    base, cand = runs
    easy = {**CFG, "gate": {"min_pass_rate": 0, "max_blockers": 99, "max_miss_rate": 0.20, "min_failed_labels": 5}}
    labels = calibrate({**base.keyed_verdicts(), **cand.keyed_verdicts()}, str(ROOT / "labels/human_labels.jsonl"))
    ok, reasons = gate(cand, easy, base, check_ceiling(labels, cand.severities, easy))
    assert not ok and len(reasons) == 1 and "2 of the 5" in reasons[0] and "grounded.claims_supported" in reasons[0]
    loose = {**easy, "gate": {**easy["gate"], "max_miss_rate": 0.40}}
    assert gate(cand, loose, base, check_ceiling(labels, cand.severities, loose)) == (True, [])


def test_a_ceiling_with_no_labels_says_it_was_not_checked(tmp_path, monkeypatch, capsys):
    from lintel.cli import main
    monkeypatch.chdir(ROOT)
    run = ["run", "runs/candidate.jsonl", "--no-gate", "--out", str(tmp_path), "--labels", "missing.jsonl"]
    main(run)
    assert "ceiling wasn't checked" in capsys.readouterr().out
    assert all("ceiling wasn&#x27;t checked" in f.read_text(encoding="utf-8") or "ceiling wasn't checked" in f.read_text(encoding="utf-8")
               for f in tmp_path.iterdir())
    main([*run, "--layers", "lint,contract"])  # no judge, so there's nothing for a ceiling to cover
    assert "Note:" not in capsys.readouterr().out


@pytest.mark.parametrize("value", ["20", "-0.1", "true", "high"])
def test_a_ceiling_that_is_not_a_share_is_explained(tmp_path, monkeypatch, capsys, value):
    from lintel.cli import main
    main(["init", str(tmp_path)])
    monkeypatch.chdir(tmp_path)
    f = tmp_path / "lintel.yaml"
    f.write_text(f.read_text(encoding="utf-8").replace("max_miss_rate: 0.20", f"max_miss_rate: {value}"), encoding="utf-8")
    assert main(["run", "runs/candidate.jsonl"]) == 2
    assert "max_miss_rate" in capsys.readouterr().err
