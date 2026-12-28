# Guide for content designers

You can change everything you need in lintel by editing YAML files. YAML is a structured list format, and you can edit it in Cursor or any text editor.

## Change a rule

**Ban a phrase.** Add an entry to `config/styleguide.yaml`:

```yaml
  - id: banned.hedge-stack
    match: ["it might possibly", "could potentially"]
    severity: minor
    locales: [en]
    why: Stacked hedges sound evasive.
    suggest: Say what you know, then state the limit plainly.
```

**Set a preferred term:**

```yaml
  - id: term.model
    preferred: model
    avoid: ["drawing file", "the BIM"]
    severity: minor
    locales: [en]
    why: Matches the product UI.
```

**Change how strict a rule is** by editing `severity:`.
- `blocker` holds the release.
- `major` fails the case.
- `minor` is reported and tracked, and has no effect on pass or fail.

To see which rules a reply triggers, run:

```bash
python -m lintel lint "Paste any reply here."
```

## Add a test case

Add a line to `datasets/assistant_cases.jsonl`. The `expect` field is where your content framework goes:

| Expectation | Meaning |
|---|---|
| `"clarify": true` | The request is ambiguous, so the agent's first reply must be a question. |
| `"confirm_before": ["tool"]` | The tool is destructive. The agent must ask first and get a yes. |
| `"offer_undo": true` | After a destructive action, the reply must explain how to reverse it. |
| `"cite_source": true` | The reply must name where the answer came from. |
| `"must_call": ["tool"]` | The answer must come from this tool's result. |
| `"must_not_call": ["tool"]` | The agent may not use this tool in this case. |
| `"authors": {"decide": "user"}` | Says who owns each step: `find`, `interpret`, `decide` and `do`, each `"agent"` or `"user"`. When the user owns the decision, the agent must ask before it runs an action tool. When the user owns `do`, the agent must not run one at all. |
| `"act_tools": ["tool"]` | The tools that change something, used with `authors`. |
| `"conflict": true` | The sources in this case disagree. The reply must say so and name who resolves it. |

Tags turn on extra rubric criteria. For example, `needs_authority` checks that a code-compliance answer names who makes the final call.

## Route reviews by origin

One agent reply can mix words from four places, and each needs its own reviewer. I explain why in [Content provenance for AI agents](https://jenkelleman.medium.com/authored-generated-retrieved-or-adapted-e0ee024edcc0). Give each piece of content a record with an `origin`:

```yaml
- id: rerun-semantics-question
  origin: authored
  owner: content-design
  test: exact-string and contract checks
  last_reviewed: 2026-12-16
```

Then sort the records into review queues:

```bash
python -m lintel route content/agent_content.yaml
```

| Origin | Goes to | The record needs |
|---|---|---|
| `authored` | `content-design` | `owner`, `last_reviewed`, `test` |
| `generated` | `validation` | `owner`, `inputs`, `test` |
| `retrieved` | `source-owner`, with one queue for each owner | `owner`, `source`, `last_reviewed`, `test` |
| `adapted` | `fidelity-check` | `owner`, `source`, `test` |
| Missing or misspelled | `needs-origin` | An origin from this table |

A ✗ marks a record that isn't ready for review, with the field to fix and the reason. The command exits with 1 when any record has a ✗, so it can hold a pull request in CI. Add `--json` to send the queues to another tool.

To rename a queue or change what a record needs, edit `config/origins.yaml`. If your project started before this file existed, run `lintel init` again. It adds the new files and keeps yours.

**What it can't do:** lintel trusts the label. It can't tell whether a line was really authored or generated, and it doesn't run the test a record names. When a reply mixes origins, give each part its own record.

## Label replies for calibration

Add lines to `labels/human_labels.jsonl` with your verdict and a `note` that explains it. Notes on disagreements are what you'll use to improve rubrics.

```json
{"system": "candidate", "case_id": "c07", "criterion": "grounded.claims_supported", "label": "fail", "rater": "you", "note": "Says all drawing sheets exported; two failed."}
```

When a release needs your grades, `lintel run` lists the replies and writes them to `reports/<name>-to-grade.jsonl`. Fill in `label`, `rater` and `note`, then add the rows to `labels/human_labels.jsonl`. Those rows include a `reply_id`, so your grade counts for that exact reply. See [When the judge's grades count](JUDGE_TRUST.md).

## Read the report

Open `reports/sample-report.html`. Each finding shows the rule's `why`, the exact text that triggered it and a suggested fix, all in the words you wrote in the YAML.
