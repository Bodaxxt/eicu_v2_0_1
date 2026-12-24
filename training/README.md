# Training

    python training/train.py

One command from the repository root, about two and a half minutes, no
network. It rebuilds everything in `model_artifacts_v2/` from
`multilabel_cohort.csv` and leaves the old `model_artifacts/` alone.
`train.py` holds the design and the reasons for it; `common.py` is the
deterministic feature preparation shared with inference, and
`predict.py` is the inference contract. Start with
`model_artifacts_v2/REPORT.md` for the numbers.
