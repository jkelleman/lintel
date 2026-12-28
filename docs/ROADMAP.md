# Roadmap

This page covers how lintel gets into people's hands, and what it learns to do next.

## Packaging: four ways to use lintel

| Phase | Option | Who it's for | How they use it | Status |
|---|---|---|---|---|
| 1 | **Web app** | Content designers, product managers, reviewers | Open a link, paste a reply or upload conversations, read the report | Built |
| 2 | **Python package** | Engineers | `pip install lintel-evals`, then run `lintel` commands | Ready to publish |
| 3 | **GitHub Action** | Engineering teams | Add a few lines to a CI workflow | Built |
| 4 | **Desktop app** | People who prefer not to use a terminal | Download and double-click | Later |

### Phase 1: web app

**Goal:** anyone can try lintel in a browser in under a minute, with nothing to install.

**How it works:** the page loads Pyodide, a version of Python that runs inside the browser, and then runs lintel's real Python code. There's no server. Conversations people upload stay on their own computer.

**Version 1 scope**
- **Check a reply:** paste one agent reply and see wording findings, with the reason and a fix for each.
- **Run the sample:** run the full check on the sample baseline and candidate, and read the report.
- **Test your own conversations:** upload your own cases and traces, with an optional baseline, and download the report.

**Limits:** the web app uses the offline heuristic judge. The Claude judge needs an API key, and a key can't be kept secret in a public web page, so it stays in the Python package.

**Later:** edit the style guide in the browser and download it as YAML; save rules between visits.

**Where it lives:** [`docs/app.html`](app.html), published at [jkelleman.github.io/lintel/app.html](https://jkelleman.github.io/lintel/app.html). The Python bundle it loads is built by `scripts/build_web.py`, and CI checks that the bundle matches the code.

### Phase 2: Python package

**Goal:** engineers install lintel with one command.

**Steps**
1. Publish under the name `lintel-evals`, since `lintel` is already taken on PyPI. The command people run stays `lintel`.
2. Build the wheel and source package with `python -m build`.
3. Do a practice upload to TestPyPI.
4. Publish from GitHub when a version tag like `v0.2.0` is pushed, using PyPI's trusted publishing (no passwords or tokens stored in the repo).

**One-time setup by the repo owner:** create a PyPI account and add `jkelleman/lintel` as a trusted publisher for `lintel-evals`. The steps are in [PUBLISHING.md](PUBLISHING.md).

### Phase 3: GitHub Action

**Goal:** a team adds lintel to its CI in a few lines.

```yaml
- uses: actions/checkout@v4
- uses: jkelleman/lintel@main
  with:
    traces: runs/candidate.jsonl
    baseline: runs/baseline.jsonl
```

The action installs lintel, runs the checks, writes the report into the job summary, uploads the HTML report as a build artifact, and fails the job when the gate says hold. Its outputs (`ship`, `pass-rate`, `report`) let later steps react to the result. It's defined in [`action.yml`](../action.yml), and this repo's CI runs it on every push.

The repo using the action needs a `lintel.yaml` with its rules. Running `lintel init` once creates one with starter rules.

| Input | Default | What it does |
|---|---|---|
| `traces` | (required) | JSONL traces for the version under test |
| `baseline` | none | JSONL traces for the current version, for per-case comparison |
| `config` | `lintel.yaml` | Path to the config |
| `labels` | none | Human labels for judge calibration |
| `judge` | `heuristic` | `claude` uses Claude as the judge; set `ANTHROPIC_API_KEY` as a secret in the job's `env` |
| `fail-on-hold` | `true` | Fail the job when the gate says hold |
| `report-name` | `lintel-report` | Name for the report files and artifact |

**Later:** tag a `v0` release so teams can pin a version, and list the action on the GitHub Marketplace.

### Phase 4: desktop app

**Why it's last:** a signed Mac app needs a paid Apple developer account ($99 a year) and notarization so macOS doesn't block it. The web app reaches the same people with far less overhead. Revisit this if teams ask for an offline app with local file access.

## Features

- **Authorship checks (built).** Cases can say who owns each step (find, interpret, decide, do). lintel flags agents that quietly pick a side when sources disagree, or that make a decision the person owns. See [Who authors each step](EXPLAINED.md#who-authors-each-step).
- **Review routing by origin (built).** `lintel route` reads the origin of each content record (authored, generated, retrieved or adapted) and sends it to the queue that can review it. See [Route reviews by origin](FOR_CONTENT_DESIGNERS.md#route-reviews-by-origin).
- **Uncertainty playbook.** For each step, what the agent should do when it isn't sure: when information contradicts itself, when a source is missing, and when a step breaks partway through. Each answer becomes a contract.
- **Interface text from code.** Read button, heading and link text straight from JSX files and design tokens, so the web app's UI checks run in CI.
- **Color-only state cues.** Flag states shown by color alone, using a screenshot or the component code.
- **MCP trace adapter.** Convert MCP client logs into lintel traces, so agents built on MCP servers (such as Autodesk Platform Services servers) can run through the same checks.
- **Write-tool policy pack.** A contract set for agents that change models: every write needs a confirmation, a summary of the scope, and an undo path.
- **Pairwise judging** with swapped positions, for A/B prompt tests.
- **Disagreement queue.** Send judge and human disagreements to a weekly rubric review and track κ over time.
- **Vale export.** Write level 1 rules as a Vale style, so the same rules also run in docs pipelines.
- **More languages.** Extend language detection beyond English and Spanish.
