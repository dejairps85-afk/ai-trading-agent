"""Purged walk-forward evaluation grouped by trading session."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Iterable

from dataset import Sample
from governor import CentroidRegimeClassifier, Regime
from labels import label_sample


@dataclass(frozen=True)
class FoldResult:
    test_session: str
    train_sessions: tuple[str, ...]
    samples: int
    correct: int
    abstained: int
    confusion: dict[str, int]

    @property
    def accuracy(self) -> float:
        evaluated = self.samples - self.abstained
        return self.correct / evaluated if evaluated else 0.0


def walk_forward(samples: Iterable[Sample], min_train_sessions: int = 5,
                 min_confidence: float = 0.65) -> list[FoldResult]:
    data = list(samples)
    sessions = sorted({sample.session for sample in data})
    results: list[FoldResult] = []
    for index in range(min_train_sessions, len(sessions)):
        train_names = tuple(sessions[:index])
        test_name = sessions[index]
        train = [(sample.features, label_sample(sample)) for sample in data
                 if sample.session in train_names and label_sample(sample) is not Regime.UNKNOWN]
        test = [sample for sample in data if sample.session == test_name]
        if not train or not test or len({label for _, label in train}) < 2:
            continue
        model = CentroidRegimeClassifier(version=f"wf-{test_name}")
        model.fit(train)
        correct = abstained = 0
        confusion: Counter[str] = Counter()
        for sample in test:
            actual = label_sample(sample)
            prediction = model.predict(sample.features)
            if actual is Regime.UNKNOWN or prediction.confidence < min_confidence:
                abstained += 1
                continue
            correct += int(prediction.regime is actual)
            confusion[f"{actual.value}->{prediction.regime.value}"] += 1
        results.append(FoldResult(test_name, train_names, len(test), correct,
                                  abstained, dict(confusion)))
    return results
