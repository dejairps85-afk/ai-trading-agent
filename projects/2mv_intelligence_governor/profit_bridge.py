"""Read-only Profit observer bridge. It contains no order surface."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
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
    def age_ms(self) -> float:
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
    required = {"schema_version", "observer_version", "environment", "symbol",
                "chart", "session", "brick_seq", "event_timestamp_brt",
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
    if raw["symbol"] not in {"WINFUT", "WIN"} or raw["chart"] != "RENKO8R":
        raise BridgeValidationError("wrong_instrument_or_chart")
    if type(raw["brick_seq"]) is not int or raw["brick_seq"] < 0:
        raise BridgeValidationError("invalid_brick_seq")
    event_time = _aware(raw["event_timestamp_brt"], "event_timestamp_brt")
    receipt = _aware(raw["received_at_utc"], "received_at_utc")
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
    event = ObserverEvent(
        SCHEMA_VERSION, str(raw["observer_version"]), environment,
        raw["symbol"], raw["chart"], str(raw["session"]), raw["brick_seq"],
        event_time, receipt, values["open"], values["high"], values["low"],
        values["close"], values["volume"], values["aggression"],
        market_provenance, bid, ask, book_provenance)
    if event.age_ms < 0:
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

    def ingest(self, raw: dict) -> BridgeOutcome:
        try:
            event = parse_event(raw)
        except BridgeValidationError as exc:
            session = str(raw.get("session") or "__unknown__")
            self.coverage.setdefault(session, Counter())[exc.reason] += 1
            self.audit.append({"kind": "abstention", "session": session,
                               "reason": exc.reason, "effective_action": "hold"})
            return BridgeOutcome("abstained", exc.reason, "hold", None, 0)
        session_stats = self.coverage.setdefault(event.session, Counter())
        identity = event.identity()
        key = (event.session, event.brick_seq)
        if identity in self.identities:
            session_stats["duplicate_reevaluation"] += 1
            return BridgeOutcome("duplicate", "duplicate_reevaluation", "hold",
                                 identity, self.revisions[key])
        last = self.last_seq.get(event.session)
        if last is not None and event.brick_seq > last + 1:
            session_stats["brick_gap"] += event.brick_seq - last - 1
        if last is not None and event.brick_seq < last:
            session_stats["out_of_order"] += 1
            return BridgeOutcome("abstained", "out_of_order", "hold", identity, 0)
        previous = self.latest_by_brick.get(key)
        if previous is not None:
            self.revisions[key] += 1
            status, reason = "revision", "brick_reevaluation_changed"
            session_stats["revision"] += 1
        else:
            status, reason = "accepted", "observer_event"
            session_stats["accepted"] += 1
        if event.market_provenance != "independent":
            session_stats["unproven_market_provenance"] += 1
            status, reason = "shadow_only", "unproven_market_provenance"
        if event.book_provenance != "independent":
            session_stats["unproven_book_provenance"] += 1
        self.identities.add(identity)
        self.latest_by_brick[key] = identity
        self.last_seq[event.session] = max(event.brick_seq, last or event.brick_seq)
        self.audit.append({
            "kind": "observer_event", "status": status, "reason": reason,
            "effective_action": "hold", "event_sha256": identity,
            "revision": self.revisions[key], "event": {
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
            outcomes.append(self.ingest(raw))
        return outcomes

    def coverage_report(self) -> dict[str, dict[str, int]]:
        return {session: dict(counts) for session, counts in sorted(self.coverage.items())}
