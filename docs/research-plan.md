# Research plan

**Question:** Does dependency-aware telemetry improve root-cause ranking over a service-only baseline under unseen incident conditions?

**Hypothesis:** Neighbor features improve ranking when symptoms propagate upstream, but may overfit a fixed graph or a simulator's propagation rules.

**M01 boundaries:** synthetic data; one topology; single-root incidents; all fault categories available during training; retrospective post-onset ranking; no logs, spans, real service integration or forecasting. There is no demonstrated cross-system generalization. A per-window false-positive rate can hide high incident-level alert burden.

**Next evaluation:** separate train, validation and test by incident; reserve entire fault types or systems for domain-shift experiments; prevent future telemetry and onset labels from reaching inference features; track incident-level false alarms, first-alert timing and top-k root ranking. Include uncertainty intervals across independent episodes and compare feature ablations, including graph-free ranking. Freeze test data and protocol before optimization. Do not tune against the reference test scores.

**Potential public resources:** https://github.com/phamquiluan/RCAEval and https://github.com/open-telemetry/opentelemetry-demo (not downloaded or integrated in M01).
