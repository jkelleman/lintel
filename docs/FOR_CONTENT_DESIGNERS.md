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

## Label replies for calibration

Add lines to `labels/human_labels.jsonl` with your verdict and a `note` that explains it. Notes on disagreements are what you'll use to improve rubrics.

```json
{"system": "candidate", "case_id": "c07", "criterion": "grounded.claims_supported", "label": "fail", "rater": "you", "note": "Says all drawing sheets exported; two failed."}
```

## Read the report

Open `reports/sample-report.html`. Each finding shows the rule's `why`, the exact text that triggered it and a suggested fix, all in the words you wrote in the YAML.
