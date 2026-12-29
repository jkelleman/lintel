<p align="center">
  <picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/card.png"><img src="docs/assets/card.gif" alt="Lintel: a release gate for agent replies. Stops an AI assistant from shipping if it claims a task worked when it didn’t. Animation: 12 blue squares for passing cases, 2 gray for failing ones, then a yellow Held tag." width="100%"></picture>
</p>

<p align="center">
  <a href="https://github.com/jkelleman/lintel/actions/workflows/evals.yml"><img src="https://github.com/jkelleman/lintel/actions/workflows/evals.yml/badge.svg" alt="evals workflow"></a>
  <img src="https://img.shields.io/badge/tests-103%20passing-2347e8" alt="103 tests passing">
  <img src="https://img.shields.io/badge/python-3.10%2B-ffe066" alt="Python 3.10+">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-2347e8" alt="MIT license"></a>
</p>

# lintel

lintel tests an AI agent before it ships. It reads what the agent said and what it did, marks the problems the way an editor marks up a draft, and decides whether a new version is ready to release.

**ELI5:** Think of a new assistant at an architecture firm. Before they work alone, someone checks: Do they use the firm's words? Do they ask before deleting anything? When a job half-fails, do they say so? lintel runs those checks on AI agents, automatically, on every change.

Content designers write the rules in plain YAML. Engineers run it in CI.

**[Try lintel in your browser](https://jkelleman.github.io/lintel/app.html)**: paste a reply, add a rule, or run a full check. Nothing to install.

> Inspired by the Autodesk content design leadership. The sample domain is an assistant inside AEC design software.

## Why Autodesk

Autodesk Assistant is moving from answering questions to taking actions in people's design files. lintel tests the moments that matter most when an agent acts:

- **Before it changes a model:** Did it ask first and explain how to undo the change?
- **When a job half-finishes:** Did it say which drawing sheets failed, or claim success?
- **When a decision belongs to the professional:** Did it lay out the options and wait?

See [how each part maps to Autodesk's public AI work](docs/WHY_AUTODESK.md) and a [90-day pilot plan](docs/EXPLAINED.md#6-a-90-day-pilot) for one Autodesk Assistant surface. lintel is an independent project and isn't affiliated with Autodesk.

<p align="center">
  <a href="https://jkelleman.github.io/lintel/demo.html"><img src="docs/assets/demo.gif" alt="30-second demo: check a reply against the style guide, test a new agent version against the last one, then read the report." width="100%"></a>
  <br><sub>30-second demo. <a href="https://jkelleman.github.io/lintel/demo.html">Watch the video version</a> to pause or jump to a step.</sub>
</p>

## How it works

lintel checks each conversation at four levels, cheapest first:

1. **Lint:** wording follows the style guide.
2. **Contracts:** the reply has the right parts for the situation, such as after an error.
3. **Trajectory:** the agent did the right things, in the right order, and reported them honestly. It also checks who owns each step: when sources disagree or a decision belongs to the person, the agent says so and hands it back.
4. **Judge:** the reply is accurate and useful, graded against a rubric. Calibration checks how far to trust the judge.

```mermaid
flowchart LR
    A["Agent conversations<br/>what it said and did"] --> L1
    subgraph ladder ["lintel checks, cheapest first"]
        direction LR
        L1["1. Lint<br/>words and terms"] --> L2["2. Contracts<br/>right parts for the situation"]
        L2 --> L3["3. Trajectory<br/>tools, order, honesty"]
        L3 --> L4["4. Judge<br/>rubric scores"]
    end
    H["Human labels"] -.-> C["Calibration<br/>can we trust the judge?"]
    C -.-> L4
    B["Last version's results"] --> G
    L4 --> G{"Release gate"}
    G -->|all checks pass| S["Ship"]
    G -->|a blocker or a<br/>high-risk regression| X["Hold"]
    G --> R["Report<br/>findings, evidence, fixes"]

    classDef step fill:#FFFFFF,stroke:#2347E8,stroke-width:2px,color:#1A1A1A
    classDef input fill:#F7F6F2,stroke:#C9C7BF,color:#1A1A1A
    classDef ship fill:#E8F5EC,stroke:#1F7A3D,stroke-width:2px,color:#1F7A3D
    classDef hold fill:#FDECEA,stroke:#B42318,stroke-width:2px,color:#B42318
    classDef gate fill:#2347E8,stroke:#2347E8,color:#FFFFFF
    class L1,L2,L3,L4,C,R step
    class A,H,B input
    class S ship
    class X hold
    class G gate
    style ladder fill:#FFF8D6,stroke:#FFE066,color:#1A1A1A
```

**In the sample run,** the new agent version passes 13 of 15 cases, up from 5. The gate still holds it, because it told the user "Done!" when two drawing sheets failed to export. One serious regression is enough to hold a release.

<details>
<summary><b>See where lintel fits in a team's workflow</b></summary>

```mermaid
flowchart LR
    W["Write the standard<br/>style guide, contracts, rubrics"] --> D["Design the conversation<br/>spec traces"]
    D --> B["Build and change<br/>prompts, tools, models"]
    B --> CI{{"lintel in CI<br/>on every change"}}
    CI -->|hold| B
    CI -->|ship| RV["Review before release<br/>report as evidence"]
    RV --> P["Release"]
    P --> M["Monitor<br/>weekly sampled conversations"]
    M -->|new failure| T["Add it as a test case"]
    T --> CI
    M -.->|known limits| TC["Transparency card"]
    PA["Partner agents"] --> CI

    classDef step fill:#FFFFFF,stroke:#2347E8,stroke-width:2px,color:#1A1A1A
    classDef lintel fill:#2347E8,stroke:#2347E8,color:#FFFFFF
    classDef soft fill:#F7F6F2,stroke:#C9C7BF,color:#1A1A1A
    class W,D,B,RV,P,M,T step
    class CI lintel
    class TC,PA soft
```

</details>

## Try it

The fastest way is the [web app](https://jkelleman.github.io/lintel/app.html). To run it on your own machine:

```bash
pip install -e ".[dev]"
python -m lintel lint "Simply click on Export. It's guaranteed to work!"
python -m lintel run runs/candidate.jsonl --baseline runs/baseline.jsonl
```

To send each piece of agent content to the right reviewer, label where it came from and run:

```bash
python -m lintel route content/agent_content.yaml
```

See [Route reviews by origin](docs/FOR_CONTENT_DESIGNERS.md#route-reviews-by-origin).

`run` writes an HTML report to `reports/`. To check every pull request, add the [GitHub Action](docs/ROADMAP.md#phase-3-github-action). lintel runs offline by default. Add `--judge claude` to use Claude as the judge (needs `pip install -e ".[claude]"` and an API key).

## About this project

I built lintel to show how content design can own AI quality, from the style guide all the way to the release decision. It shows:

- **Content systems as code.** A style guide, an error-recovery framework and rubrics that run on every change, written so content designers can edit them.
- **Eval design for agents.** Checks on what an agent does (confirmations, clarifying questions, honest reporting, undo) as well as what it says.
- **LLM-as-judge with calibration.** One criterion per judge call, with each criterion checked against human labels using Cohen's κ before it can gate a release. Calibration also reports how often the judge passes a bad reply (miss rate) or fails a good one (false-block rate). Until the judge earns a blocker, [people decide it](docs/JUDGE_TRUST.md).
- **Product judgment.** Severity levels, a per-case release gate, 16 use cases, and a [90-day pilot plan](docs/EXPLAINED.md#6-a-90-day-pilot) for an Autodesk Assistant surface.

It builds on my work at Microsoft, where I led the Fabric Unified Error Framework and trained human reviewers and LLM judges to grade AI output consistently. The [case study](docs/CASE_STUDY.md) covers the decisions and the alternatives I rejected.

## Learn more

| Read | For |
|---|---|
| [Autodesk context](docs/WHY_AUTODESK.md) | How each part of lintel maps to Autodesk's public AI announcements |
| [Explainer](docs/EXPLAINED.md) | What lintel is, why evals are becoming standard practice (with sources), and how it fits Autodesk's AI workflow |
| [Use cases](docs/USE_CASES.md) | 16 ways teams can use lintel, with steps and examples |
| [Vocabulary](docs/VOCABULARY.md) | AEC terms like drawing sheets and RFIs, Autodesk product names, and eval terms |
| [Sample report](reports/sample-report.md) | What a lintel report looks like ([styled version](https://jkelleman.github.io/lintel/sample-report.html)) |
| [Case study](docs/CASE_STUDY.md) | Design decisions, alternatives I rejected, and what the sample run shows |
| [For content designers](docs/FOR_CONTENT_DESIGNERS.md) | How to change rules, add cases and label replies |
| [When the judge's grades count](docs/JUDGE_TRUST.md) | The rule for trusting the judge, why the limits are what they are, and the options I rejected |
| [Writing rubrics](docs/WRITING_RUBRICS.md) | How to write rubric questions a judge can follow |
| [Roadmap](docs/ROADMAP.md) | The web app, Python package, GitHub Action and features to come |

<details>
<summary><b>Repo map and roadmap</b></summary>

```
config/      styleguide, contracts, origins         rules owned by content design
content/     agent_content.yaml                     sample content records, labeled by origin
rubrics/     grounded, useful, voice, authorship    one criterion per judge call
datasets/    assistant_cases.jsonl                  cases and expected behavior
runs/        baseline.jsonl, candidate.jsonl        agent traces
labels/      human_labels.jsonl                     human labels for calibration
lintel/      lint, contracts, trajectory, judge, calibrate, runner, report, route, cli
reports/     sample-report.html, .md, .json
docs/        explainer, use cases, vocabulary, case study, rubric guide, content designer guide, Autodesk context
action.yml   GitHub Action that runs lintel on pull requests
.cursor/     rules for extending lintel in Cursor
```

All data here is sample data. I wrote the human labels for this demo to show how calibration works.

**Roadmap**

- **MCP trace adapter.** Convert MCP client logs into lintel traces. Agents built on Autodesk Platform Services MCP servers could then run through the same checks.
- **Write-tool policy pack.** A contract set for agents that change models: every write needs a confirmation, a summary of the scope, and an undo path.
- **Pairwise judging** with swapped positions, for A/B prompt tests.
- **Disagreement queue.** Send judge and human disagreements to a weekly rubric review and track κ over time.
- **Vale export.** Write level 1 as a Vale style, so the same rules also run in docs pipelines.

</details>

---

Built by Jen Kelleman, conversation and content designer for AI agents. Find me on [LinkedIn](https://linkedin.com/in/jenniferkelleman), at [aiwithjen.com](https://aiwithjen.com/) or on [GitHub](https://github.com/jkelleman). MIT license.
