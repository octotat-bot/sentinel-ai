# M04 — Graph neural root-cause ranking

## M03b local result (reported by owner)
90 episodes (54 train, 18 validation, 18 test); test: 11/12 incidents detected, 0/6 healthy alerts, event F1 95.65%, median delay 2 batches. End-to-end Top-1: heuristic 9/12, service-only RF 8/12, graph-feature RF 11/12. These are controlled fixed-topology results, not production reliability.

## Reproduce neural comparison

Install PyTorch in the existing Python virtual environment:

```bash
python -m pip install torch
python -m unittest discover -s tests -v
python -m sentinel.gnn
```

Use the original artifacts/live_full capture and artifacts/live_ml model/splits without overwriting or retraining the baseline. Training uses active snapshots from training episodes only. Early stopping uses validation cross entropy. Both neural models use identical node input features, hidden widths, optimizer and three initialization seeds; the graph-free control replaces dependency and caller messages with zeros. The two-round directed GNN learns aggregations of immediate dependency and caller embeddings. Cross entropy ranks one root across six candidates; the probability scores are not calibrated confidence. The three-seed ensemble averages node probabilities.

The existing detector and alert policy remain frozen. All methods rank the same first valid alert; missed/early/late incidents count as failures for end-to-end accuracy. The original M03 test has already been viewed and is exploratory, not a fresh confirmatory test.

## Independent capture

After the exploratory comparison, collect an additional independent holdout with different request volume and random seed:

```bash
python -m sentinel.live collect --episodes 45 --seed 731 --requests 6 --out artifacts/live_holdout
python -m sentinel.gnn --holdout artifacts/live_holdout
```

The holdout is evaluated only after training/early stopping; it never enters feature normalization or fitting. The script retrains the same fixed CPU recipe, not a holdout-tuned model. Keep these results separate. A different seed alone cannot prove independence; collect new HTTP measurements and do not reuse the original files. Do not tune on this holdout. It tests workload shift, not new topology or fault family generalization. Record all results even if the GNN loses.

Outputs: artifacts/gnn/rankers.pt (state dicts and training normalization), artifacts/gnn/evaluation.json. Generated artifacts remain local. This code was committed but not execution-tested by the assistant; run the tests locally.
