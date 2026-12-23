"""Fail-closed shadow/simulator runtime and append-only audit records."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path

from governor import Action, CentroidRegimeClassifier, FeatureVector, SimulatorPolicy


@dataclass(frozen=True)
class RuntimeConfig:
    mode: str = "SHADOW"
    account_mode: str = "SIMULATOR"

    def validate(self) -> None:
        if self.mode not in {"SHADOW", "SIMULATOR"}:
            raise ValueError("mode must be SHADOW or SIMULATOR")
        if self.account_mode != "SIMULATOR":
            raise ValueError("real account is forbidden")


class AuditLog:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.previous = "0" * 64
        if self.path.exists():
            self._resume_verified()

    def _resume_verified(self) -> None:
        previous = "0" * 64
        with self.path.open(encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                try:
                    record = json.loads(line)
                    digest = record.pop("sha256")
                except (json.JSONDecodeError, KeyError) as exc:
                    raise ValueError(f"invalid audit record at line {line_number}") from exc
                if record.get("previous") != previous:
                    raise ValueError(f"broken audit chain at line {line_number}")
                encoded = json.dumps(record, sort_keys=True, separators=(",", ":"))
                expected = hashlib.sha256(encoded.encode()).hexdigest()
                if digest != expected:
                    raise ValueError(f"audit hash mismatch at line {line_number}")
                previous = digest
        self.previous = previous

    def append(self, payload: dict) -> str:
        record = {"previous": self.previous, **payload}
        encoded = json.dumps(record, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(encoded.encode()).hexdigest()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({**record, "sha256": digest}, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        self.previous = digest
        return digest


class GovernorRuntime:
    def __init__(self, model: CentroidRegimeClassifier, policy: SimulatorPolicy,
                 config: RuntimeConfig, audit: AuditLog) -> None:
        config.validate()
        self.model, self.policy, self.config, self.audit = model, policy, config, audit

    def evaluate(self, features: FeatureVector, *, daily_lock: bool = False) -> dict:
        prediction = self.model.predict(features)
        decision = self.policy.decide(features, prediction,
                                      account_mode=self.config.account_mode,
                                      daily_lock=daily_lock)
        effective = decision.action if self.config.mode == "SIMULATOR" else Action.HOLD
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "mode": self.config.mode,
            "account_mode": self.config.account_mode,
            "features": asdict(features),
            "prediction": {"regime": prediction.regime.value,
                           "confidence": prediction.confidence,
                           "model_version": prediction.model_version},
            "recommended_action": decision.action.value,
            "effective_action": effective.value,
            "reason": decision.reason,
        }
        payload["audit_sha256"] = self.audit.append(payload)
        return payload
