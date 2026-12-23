"""Read-only Profit observer bridge. It contains no order surface."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
from typing import Iterable

from runtime import AuditLog


SCHEMA_VERSION = "qf-gov-profit-observer-v1"
ALLOWED_ENVIRONMENTS = {"SIMULATOR", "REPLAY"}
ALLOWED_PROVENANCE = {"independent", "replay_reconstructed", "unknown"}


class BridgeValidationError(ValueError):
    def __init__(self, reason: str, detail: str = "") -> None:
        self.reason = reason
        super().__init__(f"{reason}: {detail}" if detail else reason)


@dataclass(frozen=True)
class ObserverEvent:
    schema_version: str
    observer_version: str
    environment: str
    clock_context: str
    symbol: str
    chart: str
    session: str
    brick_seq: int
    event_timestamp_brt: datetime
    received_at_utc: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    aggression: float
    market_provenance: str
    bid: float | None = None
    ask: float | None = None
    book_provenance: str = "unknown"

    @property
    def age_ms(self) -> float | None:
        if self.clock_context == "historical_replay":
            return None
        return (self.received_at_utc - self.event_timestamp_brt.astimezone(
            timezone.utc)).total_seconds() * 1000

    def identity(self) -> str:
        payload = asdict(self)
        payload["event_timestamp_brt"] = self.event_timestamp_brt.isoformat()
        payload["received_at_utc"] = self.received_at_utc.isoformat()
        # Receipt differs between duplicate deliveries and is not market identity.
        payload.pop("received_at_utc")
        return hashlib.sha256(json.dumps(payload, sort_keys=True,
                                         separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class BridgeOutcome:
    status: str
    reason: str
    effective_action: str
    event_sha256: str | None
    revision: int


def _finite(value, name: str) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise BridgeValidationError("invalid_number", name)
    return float(value)


def _aware(value: str, name: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise BridgeValidationError("invalid_timestamp", name) from exc
    if parsed.tzinfo is None:
        raise BridgeValidationError("timezone_required", name)
    return parsed


def parse_event(raw: dict) -> ObserverEvent:
    if not isinstance(raw, dict):
        raise BridgeValidationError("json_object_required")
    required = {"schema_version", "observer_version", "environment", "symbol",
                "clock_context", "chart", "session", "brick_seq", "event_timestamp_brt",
                "received_at_utc", "open", "high", "low", "close", "volume",
                "aggression", "market_provenance", "book_provenance"}
    missing = sorted(key for key in required if key not in raw or raw[key] in (None, ""))
    if missing:
        raise BridgeValidationError("missing_fields", ",".join(missing))
    if raw["schema_version"] != SCHEMA_VERSION:
        raise BridgeValidationError("schema_mismatch")
    environment = str(raw["environment"]).upper()
    if environment not in ALLOWED_ENVIRONMENTS:
        raise BridgeValidationError("environment_forbidden", environment)
    clock_context = str(raw["clock_context"])
    expected_context = "historical_replay" if environment == "REPLAY" else "live_simulator"
    if clock_context != expected_context:
        raise BridgeValidationError("clock_context_mismatch")
    if raw["symbol"] not in {"WINFUT", "WIN"} or raw["chart"] != "RENKO8R":
        raise BridgeValidationError("wrong_instrument_or_chart")
    if type(raw["brick_seq"]) is not int or raw["brick_seq"] < 0:
        raise BridgeValidationError("invalid_brick_seq")
    event_time = _aware(raw["event_timestamp_brt"], "event_timestamp_brt")
    receipt = _aware(raw["received_at_utc"], "received_at_utc")
    if event_time.utcoffset() != timedelta(hours=-3):
        raise BridgeValidationError("event_offset_not_brt")
    if receipt.utcoffset() != timedelta(0):
        raise BridgeValidationError("receipt_offset_not_utc")
    session = str(raw["session"])
    if session != event_time.date().isoformat():
        raise BridgeValidationError("session_date_mismatch")
    # A replay event may be old, but it can never be received before its
    # represented market instant. Historical replay deliberately has no live
    # freshness; this ordering check is still required.
    if receipt < event_time.astimezone(timezone.utc):
        raise BridgeValidationError("receipt_before_event")
    values = {key: _finite(raw[key], key) for key in
              ("open", "high", "low", "close", "volume", "aggression")}
    if values["high"] < values["low"] or not (
            values["low"] <= values["open"] <= values["high"]
            and values["low"] <= values["close"] <= values["high"]):
        raise BridgeValidationError("invalid_ohlc")
    if values["volume"] < 0:
        raise BridgeValidationError("negative_volume")
    market_provenance = str(raw["market_provenance"])
    book_provenance = str(raw["book_provenance"])
    if market_provenance not in ALLOWED_PROVENANCE or book_provenance not in ALLOWED_PROVENANCE:
        raise BridgeValidationError("invalid_provenance")
    bid = None if raw.get("bid") is None else _finite(raw["bid"], "bid")
    ask = None if raw.get("ask") is None else _finite(raw["ask"], "ask")
    if (bid is None) != (ask is None) or (bid is not None and ask < bid):
        raise BridgeValidationError("invalid_book")
    if book_provenance == "independent" and (bid is None or ask is None):
        raise BridgeValidationError("independent_book_missing_quotes")
    event = ObserverEvent(
        SCHEMA_VERSION, str(raw["observer_version"]), environment, clock_context,
        raw["symbol"], raw["chart"], session, raw["brick_seq"],
        event_time, receipt, values["open"], values["high"], values["low"],
        values["close"], values["volume"], values["aggression"],
        market_provenance, bid, ask, book_provenance)
    if event.age_ms is not None and event.age_ms < 0:
        raise BridgeValidationError("receipt_before_event")
    return event


class ProfitObserverBridge:
    """Append-only ingestion. Recommendations never become actions."""

    def __init__(self, audit_path: str | Path) -> None:
        self.audit = AuditLog(audit_path)
        self.identities: set[str] = set()
        self.latest_by_brick: dict[tuple[str, int], str] = {}
        self.revisions: Counter[tuple[str, int]] = Counter()
        self.last_seq: dict[str, int] = {}
        self.coverage: dict[str, Counter[str]] = {}
        self._rehydrate()

    def _rehydrate(self) -> None:
        if not self.audit.path.exists():
            return
        with self.audit.path.open(encoding="utf-8") as handle:
            for line in handle:
                record = json.loads(line)
                kind = record.get("kind")
                session = str(record.get("session") or
                              (record.get("event") or {}).get("session") or "__unknown__")
                stats = self.coverage.setdefault(session, Counter())
                if kind == "abstention":
                    stats[str(record.get("reason") or "unknown")] += 1
                    continue
                if kind == "observer_delivery":
                    for name, count in (record.get("coverage_deltas") or {}).items():
                        stats[str(name)] += int(count)
                    continue
                if kind != "observer_event":
                    continue
                event = record.get("event") or {}
                identity = record.get("event_sha256")
                seq = event.get("brick_seq")
                if not isinstance(identity, str) or type(seq) is not int:
                    raise ValueError("invalid observer event in audit")
                key = (session, seq)
                revision = int(record.get("revision", 0))
                self.identities.add(identity)
                self.latest_by_brick[key] = identity
                self.revisions[key] = max(self.revisions[key], revision)
                self.last_seq[session] = max(seq, self.last_seq.get(session, seq))
                deltas = record.get("coverage_deltas")
                if isinstance(deltas, dict):
                    for name, count in deltas.items():
                        stats[str(name)] += int(count)
                else:
                    # Backward-compatible reconstruction for journals written
                    # before coverage deltas became explicit.
                    stats[str(record.get("status") or "accepted")] += 1

    def ingest(self, raw: dict) -> BridgeOutcome:
        try:
            event = parse_event(raw)
        except BridgeValidationError as exc:
            session = str(raw.get("session") or "__unknown__") if isinstance(raw, dict) \
                else "__unknown__"
            self.coverage.setdefault(session, Counter())[exc.reason] += 1
            self.audit.append({"kind": "abstention", "session": session,
                               "reason": exc.reason, "effective_action": "hold"})
            return BridgeOutcome("abstained", exc.reason, "hold", None, 0)
        session_stats = self.coverage.setdefault(event.session, Counter())
        identity = event.identity()
        key = (event.session, event.brick_seq)
        if identity in self.identities:
            session_stats["duplicate_reevaluation"] += 1
            self.audit.append({
                "kind": "observer_delivery", "session": event.session,
                "status": "duplicate", "reason": "duplicate_reevaluation",
                "effective_action": "hold", "event_sha256": identity,
                "coverage_deltas": {"duplicate_reevaluation": 1},
            })
            return BridgeOutcome("duplicate", "duplicate_reevaluation", "hold",
                                 identity, self.revisions[key])
        coverage_deltas: Counter[str] = Counter()
        last = self.last_seq.get(event.session)
        if last is not None and event.brick_seq > last + 1:
            gap = event.brick_seq - last - 1
            session_stats["brick_gap"] += gap
            coverage_deltas["brick_gap"] += gap
        if last is not None and event.brick_seq < last:
            session_stats["out_of_order"] += 1
            self.audit.append({"kind": "abstention", "session": event.session,
                               "reason": "out_of_order", "effective_action": "hold",
                               "event_sha256": identity})
            return BridgeOutcome("abstained", "out_of_order", "hold", identity, 0)
        previous = self.latest_by_brick.get(key)
        if previous is not None:
            self.revisions[key] += 1
            status, reason = "revision", "brick_reevaluation_changed"
            session_stats["revision"] += 1
            coverage_deltas["revision"] += 1
        else:
            status, reason = "accepted", "observer_event"
            session_stats["accepted"] += 1
            coverage_deltas["accepted"] += 1
        if event.market_provenance != "independent":
            session_stats["unproven_market_provenance"] += 1
            coverage_deltas["unproven_market_provenance"] += 1
            status, reason = "shadow_only", "unproven_market_provenance"
        if event.book_provenance != "independent":
            session_stats["unproven_book_provenance"] += 1
            coverage_deltas["unproven_book_provenance"] += 1
        self.identities.add(identity)
        self.latest_by_brick[key] = identity
        self.last_seq[event.session] = max(event.brick_seq, last or event.brick_seq)
        self.audit.append({
            "kind": "observer_event", "status": status, "reason": reason,
            "effective_action": "hold", "event_sha256": identity,
            "revision": self.revisions[key],
            "coverage_deltas": dict(coverage_deltas), "event": {
                **asdict(event),
                "event_timestamp_brt": event.event_timestamp_brt.isoformat(),
                "received_at_utc": event.received_at_utc.isoformat(),
                "age_ms": event.age_ms,
            }})
        return BridgeOutcome(status, reason, "hold", identity, self.revisions[key])

    def ingest_lines(self, lines: Iterable[str]) -> list[BridgeOutcome]:
        outcomes = []
        for line in lines:
            try:
                raw = json.loads(line)
            except json.JSONDecodeError:
                raw = {"session": "__unknown__"}
                self.coverage.setdefault("__unknown__", Counter())["invalid_json"] += 1
                self.audit.append({"kind": "abstention", "session": "__unknown__",
                                   "reason": "invalid_json", "effective_action": "hold"})
                outcomes.append(BridgeOutcome("abstained", "invalid_json", "hold", None, 0))
                continue
            if not isinstance(raw, dict):
                self.coverage.setdefault("__unknown__", Counter())["json_object_required"] += 1
                self.audit.append({"kind": "abstention", "session": "__unknown__",
                                   "reason": "json_object_required",
                                   "effective_action": "hold"})
                outcomes.append(BridgeOutcome("abstained", "json_object_required",
                                              "hold", None, 0))
                continue
            outcomes.append(self.ingest(raw))
        return outcomes

    def coverage_report(self) -> dict[str, dict[str, int]]:
        return {session: dict(counts) for session, counts in sorted(self.coverage.items())}
