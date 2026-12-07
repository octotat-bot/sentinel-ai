# Dependency-aware incident diagnosis in a controlled HTTP service graph

## Research question

Can caller and dependency measurements help localize the first failing service when downstream errors and latency propagate through a fixed application graph? SENTINEL evaluates detection, candidate ranking and short-horizon forecasting as distinct tasks. The values below come from the owner's recorded experiments. Integration replays and browser demonstrations validate the software and add no independent test cases.

## Apparatus and method

Gateway calls Orders and Authentication. Orders calls Payments and Database, Payments calls Database, and Authentication calls Cache. Each service is a real local HTTP process. Database and Cache are HTTP stand-ins. In diagnosis experiments one service receives a bounded latency or HTTP error intervention. Separate healthy episodes measure false alerts.

Each workload batch records request count, error count, error rate, mean latency and p95 latency at every service. Three observed healthy batches establish per-service calibration in the reported diagnosis protocol. Missing traffic is represented explicitly. Causal features compare current counts and latencies to calibration medians, compute current error shifts and use first differences from the preceding batch. Caller and dependency aggregates summarize immediate neighbors in each direction.

The supervised detector sees system-level aggregates. A validation-selected threshold and persistence count determine when the first alert fires. At that batch, the ranker scores all six candidate services. The intervention target, type, onset, recovery and analyst review are excluded from inference. Holding the first-alert policy fixed across rankers isolates differences in ranking. Service scores are uncalibrated. A highly ranked caller may exhibit propagated symptoms.

## Evaluation and findings

| Study | Unit and split | Recorded finding |
|---|---|---|
| Synthetic baseline | 240 simulated episodes | Detection F1 89.40%. Numerical simulation establishes a development baseline. |
| Measured diagnosis | 90 HTTP episodes, split by complete episode into 54/18/18 | Detected 11/12 test incidents, with 0/6 healthy episodes alerted. Event F1 95.65%. |
| Independent workload capture | 45 new episodes, 6 requests per batch versus 4 during training | Detected 29/30 faults, with 0/15 healthy alerts. Event precision 100%, recall 96.67%, F1 98.31%. Median detection delay 2 batches. |
| RCAEval RE1-OB | Known onset, 125 cases. Repetitions 1–3 train, 4 validate and 5 test | RF Top-1 22/25 and Top-3 23/25. Largest shift reached 20/25 and 24/25 respectively. |
| Gateway latency forecast | 64 episodes split 38/13/13. Test has 155 eligible batches and 17 positives | RF precision 40%, recall 35.29%, F1 37.50%. It warned of 4/9 measurable breach onsets and issued 9 false warning batches. |

End-to-end Top-1 counts every fault, including episodes that never produced a timely alert. On the 30 holdout faults, the heuristic ranked 24 correctly, service-only RF 22, node MLP 26, graph-feature RF 29 and directed GNN 29. Both graph methods ranked the correct service first in all 29 timely detections. The graph-feature RF is the default because it attained the same observed result with a simpler inference path. This comparison supplies no evidence of a general GNN advantage.

RCAEval uses a 300-second pre-injection and 60-second post-injection window. The experiment addresses retrospective localization with known onset. The improved Top-1 and lower Top-3 provide different information about the usefulness of its shortlist. Dataset revision and the recorded metrics are in the [RCAEval report](rcaeval-m02-results.json).

The experimental forecasting target is a new gateway latency-limit breach within two workload batches while currently below the limit. The near-threshold rule achieved higher validation F1 than the RF. Several eligible batches can precede one onset. Batch precision and onset coverage therefore have different denominators. Forecast scores are available for inspection only. See the [forecast report](m06-forecast-results.json).

## Limitations and next experiment

The workload holdout changes request volume on the same machine, fault families and six-service graph. A single additional missed fault changes its recall by 3.33 percentage points. Healthy calibration is assumed. Loopback scheduling and local contention affect latency. Ground truth identifies the experimental intervention and does not establish that the same symptom pattern identifies a cause in production.

A future confirmatory study needs independently collected episodes and an analysis plan frozen before inspection. Vary topology, workload and fault family, retain healthy controls, report the number of eligible episodes, and report every miss or false alert. The observed holdout remains available for regression and demonstration.

## Viva preparation

| Question | Answer to defend |
|---|---|
| How do you avoid leakage? | Split by episode or benchmark repetition. Calculate features from observations available at the decision batch. Fit preprocessing on training data, choose alert settings on validation and keep injection metadata outside inference. |
| Why score the first alert? | Choosing a favorable later batch would give the evaluator knowledge unavailable to a live operator. Missed, early and late alerts count against end-to-end diagnosis. |
| Why can a healthy caller look faulty? | Its response includes dependency latency and errors. Directed neighbor measurements provide context for ranking multiple affected services. |
| What does a resolved review establish? | An analyst recorded a disposition. The calibrated baseline, original scores, first-alert timestamp in batches and candidate ranking remain frozen. |
| What can a demo prove? | It can show that collection, inference, persistence and review work together. Reported model quality comes from the recorded evaluation sets. |

The [independent holdout report](m04-holdout-results.json), [neural comparison protocol](m04-gnn.md) and [forecast protocol](m06-forecast.md) contain the underlying comparisons.

To reproduce the RCAEval comparison in a fresh output directory, install the platform research lock and use the dataset revision recorded by the original run.

```bash
run_dir=$(mktemp -d)
python -m sentinel.benchmark --revision 8b6c06a7a15bcecdbf70b611a13b789c5925dc17 --cache "$run_dir/data" --out "$run_dir/results"
```
