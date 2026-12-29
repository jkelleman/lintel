# When the judge's grades count

**The decision:** The judge has to earn its say on each criterion. Until it does, people decide.

| Severity | What the judge needs before its grades count | Until then |
|---|---|---|
| Blocker | κ of 0.60 or higher, at least 20 replies that people failed, and a miss rate of 5% or lower | A person grades this release's replies on that criterion, and the release waits for them |
| Major | κ of 0.60 or higher, measured on at least 1 reply that people failed | The judge's grades are reported and block nothing |
| Minor | Nothing, since a minor finding never blocks | No change |

A person's grade always wins over the judge's grade for the same reply.

## Why

**A miss is a different mistake from a bad reply.** When the judge passes a reply that people failed, the thing that's broken is the judge. Holding the release until the judge improves would keep a good agent waiting on a problem its team can't fix by improving the agent. Asking a person to grade those replies answers the question the judge couldn't, and the release can move the same day.

**That makes a strict ceiling affordable.** A ceiling that holds the whole release has to be loose, or it blocks everything. When the result of missing the ceiling is some grading, the ceiling can match the harm. Blockers are the failures that hurt people, so they get 5%.

**The work pays for itself.** Every reply a person grades is also a label. Each release adds to the evidence that lets the judge earn the criterion.

## Why 5%, and why 20 failed replies

I found no standard miss rate for LLM judges. Several of the sources below say to set it by what a miss costs you.

- **5%** matches the [golden dataset kit](https://github.com/jkelleman/golden-dataset-kit), my test set for AI graders. It asks a judge to catch at least 95% of the failures on critical criteria.
- **20 failed replies** is the smallest number where one miss still fits under 5%.

A measured rate from a few labels says little about the true rate. This table shows the highest true miss rate that still fits the labels, at 95% confidence:

| Labeled result | Measured miss rate | The true rate could be up to |
|---|---|---|
| 0 misses in 5 | 0% | 45% |
| 1 miss in 5 | 20% | 66% |
| 2 misses in 5 | 40% | 81% |
| 1 miss in 20 | 5% | 22% |
| 0 misses in 20 | 0% | 14% |
| 0 misses in 59 | 0% | 5% |

So 20 failed replies is a starting line. It doesn't prove the judge misses fewer than 5%, which takes 59 failed replies with no misses. It does catch weak judges: A judge that really misses 40% of failures would pass this check less than 1 time in 1,000. With a looser rule of 1 miss in 5, the same judge would pass about 1 time in 3.

lintel prints the "could be up to" number beside each miss rate, so nobody reads 0% as proof.

## What happens to the sample data

| Criterion | Severity | Labels | Who decides |
|---|---|---|---|
| `claims_supported` | Blocker | κ 0.59, missed 2 of 5 | People |
| `uncertainty_signaled` | Blocker | 2 passes, no fails to test it on | People |
| `actionable_next_step` | Major | κ 0.81 | The judge |
| `answers_the_question` | Major | κ 0.13 | No one yet, reported only |

People have graded 13 of the 15 candidate replies on `claims_supported`, and both older replies on `uncertainty_signaled`. The release waits on 3 more grades: c14 and c15 on the first, and c15 on the second. The sample release still holds after that, because the agent told a user that every drawing sheet was exported when two had failed. That is a problem with the agent, and it's the one worth holding for.

## How to use it

The settings are in `lintel.yaml`:

```yaml
gate:
  judge_trust:
    min_kappa: 0.60
    max_miss_rate: 0.05
    min_failed_labels: 20
```

1. Run `lintel run` as usual. When replies need a person, lintel names them and writes them to `reports/<name>-to-grade.jsonl`.
2. Fill in `label`, `rater` and `note` for each row, then add the rows to `labels/human_labels.jsonl`.
3. Run it again. People's grades now count in the gate.

Each row carries a `reply_id`, which changes when the conversation changes. It also changes when a document in the test case changes, because the right answer may have changed with it. A grade for last week's reply can't clear this week's rewrite, and it can't help the judge earn its say either. Labels without a `reply_id` still count toward calibration.

When two people grade the same reply differently, the strictest grade counts, both for the release and for measuring the judge.

In the [web app](https://jkelleman.github.io/lintel/app.html), you can grade the waiting replies on the page, check again, and download your grades.

Projects that don't have `judge_trust` in their `lintel.yaml` keep the gate they have. Removing the block turns it off.

A grade of `na` counts only where the rubric allows it. `claims_supported` says "Never," so a reply marked `na` there still waits for a grade, and the mark is left out when lintel measures the judge.

## Options I rejected

| Option | Why I passed on it |
|---|---|
| Hold the release when the miss rate is over 20%, with at least 5 failed replies | This was the first draft. The 20% came from having 5 labels, and the number of labels should follow from the risk. One miss in 5 can hide a judge that misses most failures. |
| Hold the release until the judge improves | The agent's team can't clear the hold by improving the agent. |
| Ignore the criterion until the judge improves | Fine for a major. For a blocker, it ships replies that nobody has checked. |
| One ceiling for every severity | Majors would need far more labels for less harm avoided. |
| Require proof that the miss rate is under 5% | It takes 59 failed replies with no misses for each criterion. Most teams would never turn the judge on. |
| Use κ alone | κ can look healthy while the judge misses failures, because it treats both kinds of error the same. |

## What would change this decision

- **Too many replies to grade.** If a release has hundreds of replies, grade every reply the judge failed and a random sample of the ones it passed.
- **More labels.** At 59 or more failed replies, raise `min_failed_labels` so the check carries real proof.
- **Higher stakes.** For medical, legal or safety content, lower the ceiling, or keep people on blockers for good.
- **A new judge or rubric.** Calibrate again after changing the model, the judge prompt or the rubric question, since the old labels tested a different judge.

## What it can't do

- It measures the judge on the replies you labeled. If your labels leave out a kind of failure, the miss rate won't show it.
- People make mistakes too. Have two people grade the same replies and check that they agree before you rely on their labels.
- Labels used to tune the judge make it look better than it is. Keep some aside for the final check.

## Sources

- Hamel Husain and Shreya Shankar, who teach a course on AI evals, suggest catching more than 90% of failures and treat 80% as the minimum, with about 50 failing examples. ([validate-evaluator skill](https://github.com/hamelsmu/evals-skills/blob/main/skills/validate-evaluator/SKILL.md)) Their FAQ says to choose levels "based on the consequences for your application." ([AI Evals FAQ](https://hamel.dev/blog/posts/evals-faq/), updated November 2026)
- Hamza Tahir and Antaripa Saha of ZenML, a company that makes ML pipeline tools, show that a judge catching 80% of failures would still catch four out of four about 41% of the time. ([How to calibrate an LLM judge](https://www.zenml.io/evals/llm-judge-calibration.md), December 2026)
- Maud Nalpas of Google's Chrome team aims for 100% recall on toxicity and weighs both errors equally on brand fit. ([Build an expert judge](https://developer.chrome.com/docs/ai/evals/expert-judge), April 2026)
- Chen Feng and colleagues, researchers in the UK and at Google DeepMind, estimate a judge's error rates from a small set of human labels, then account for the uncertainty in that estimate before certifying a system. ([Noisy but Valid](https://arxiv.org/abs/2601.20913), January 2026)
- The "could be up to" numbers are one-sided 95% Clopper-Pearson bounds. `tests/test_ladder.py` checks them.
