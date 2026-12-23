"""Command line entry point for training and purged walk-forward reports."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path

from dataset import build_samples, load_csv
from governor import CentroidRegimeClassifier, Regime
from labels import label_sample
from walkforward import walk_forward


def train(csv_path: str, model_path: str, window: int, horizon: int) -> None:
    samples = build_samples(load_csv(csv_path), window, horizon)
    labelled = [(sample.features, label_sample(sample)) for sample in samples
                if label_sample(sample) is not Regime.UNKNOWN]
    model = CentroidRegimeClassifier()
    model.fit(labelled)
    payload = {"schema_version": 1, "window": window, "horizon": horizon,
               "training_samples": len(labelled), "model": model.state()}
    Path(model_path).write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")


def evaluate(csv_path: str, report_path: str, window: int, horizon: int,
             min_train_sessions: int, confidence: float) -> None:
    samples = build_samples(load_csv(csv_path), window, horizon)
    folds = walk_forward(samples, min_train_sessions, confidence)
    payload = {
        "schema_version": 1,
        "folds": [{**asdict(fold), "accuracy": fold.accuracy} for fold in folds],
        "aggregate": {
            "folds": len(folds),
            "samples": sum(fold.samples for fold in folds),
            "correct": sum(fold.correct for fold in folds),
            "abstained": sum(fold.abstained for fold in folds),
        },
    }
    Path(report_path).write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="2mv-governor")
    sub = root.add_subparsers(dest="command", required=True)
    for name in ("train", "walkforward"):
        command = sub.add_parser(name)
        command.add_argument("csv")
        command.add_argument("output")
        command.add_argument("--window", type=int, default=20)
        command.add_argument("--horizon", type=int, default=5)
        if name == "walkforward":
            command.add_argument("--min-train-sessions", type=int, default=5)
            command.add_argument("--confidence", type=float, default=.65)
    return root


def main() -> None:
    args = parser().parse_args()
    if args.command == "train":
        train(args.csv, args.output, args.window, args.horizon)
    else:
        evaluate(args.csv, args.output, args.window, args.horizon,
                 args.min_train_sessions, args.confidence)


if __name__ == "__main__":
    main()
