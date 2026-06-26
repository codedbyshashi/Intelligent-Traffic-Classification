"""
utils/flow_state_machine.py
============================
Formal lifecycle state machine for every detected network flow.

States (in order):
  NEW → DETECTED → COLLECTING → PREDICTING → QOS_ASSIGNED →
  FLOWMOD_INSTALLED → MONITORING → COMPLETED | ERROR

Follows:
  - SRP  : FSM only manages state; other modules trigger transitions
  - OCP  : New states can be added without modifying existing logic
  - DIP  : Consumers depend on FlowStateMachine interface, not concrete impl

Usage:
    from utils.flow_state_machine import FlowStateMachine, FlowState

    fsm = FlowStateMachine(flow_id="abc123")
    fsm.transition(FlowState.DETECTED)
    fsm.transition(FlowState.COLLECTING)
    print(fsm.current_state)         # FlowState.COLLECTING
    print(fsm.state_history)         # [(NEW, t0), (DETECTED, t1), ...]
"""

from __future__ import annotations

import time
import threading
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Callable, Dict, List, Optional, Set, Tuple

from utils.logger import get_logger

log = get_logger(__name__, "logs/controller.log")


# ─────────────────────────────────────────────────────────────────────────────
# State Enumeration
# ─────────────────────────────────────────────────────────────────────────────

class FlowState(Enum):
    """All valid states in the flow lifecycle."""
    NEW                = auto()   # Initial — flow detected for first time
    DETECTED           = auto()   # Packet-In event received
    COLLECTING         = auto()   # Stats polling is active
    PREDICTING         = auto()   # ML model is running prediction
    QOS_ASSIGNED       = auto()   # QoS policy has been selected
    FLOWMOD_INSTALLED  = auto()   # OpenFlow FlowMod installed in switch
    MONITORING         = auto()   # Periodic stats updates ongoing
    COMPLETED          = auto()   # Flow timed out / removed from switch
    ERROR              = auto()   # Unrecoverable error; fallback applied


# ─────────────────────────────────────────────────────────────────────────────
# Transition Table
# ─────────────────────────────────────────────────────────────────────────────

# Maps (current_state) → {valid_next_states}
_VALID_TRANSITIONS: Dict[FlowState, Set[FlowState]] = {
    FlowState.NEW:               {FlowState.DETECTED,          FlowState.ERROR},
    FlowState.DETECTED:          {FlowState.COLLECTING,        FlowState.ERROR},
    FlowState.COLLECTING:        {FlowState.PREDICTING,        FlowState.ERROR},
    FlowState.PREDICTING:        {FlowState.QOS_ASSIGNED,      FlowState.ERROR},
    FlowState.QOS_ASSIGNED:      {FlowState.FLOWMOD_INSTALLED, FlowState.ERROR},
    FlowState.FLOWMOD_INSTALLED: {FlowState.MONITORING,        FlowState.ERROR},
    FlowState.MONITORING:        {FlowState.COLLECTING,        # re-poll
                                  FlowState.COMPLETED,
                                  FlowState.ERROR},
    FlowState.COMPLETED:         set(),                        # Terminal
    FlowState.ERROR:             {FlowState.COLLECTING,        # retry
                                  FlowState.COMPLETED},        # give up
}


# ─────────────────────────────────────────────────────────────────────────────
# State Transition Event
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class StateEvent:
    """Record of a single state transition."""
    from_state:   FlowState
    to_state:     FlowState
    timestamp:    float = field(default_factory=time.time)
    reason:       str   = ""
    metadata:     dict  = field(default_factory=dict)


# ─────────────────────────────────────────────────────────────────────────────
# Flow State Machine
# ─────────────────────────────────────────────────────────────────────────────

class FlowStateMachine:
    """Thread-safe state machine for a single network flow's lifecycle.

    Parameters
    ----------
    flow_id : str
        Unique flow identifier (MD5 of 5-tuple).
    on_state_change : Callable[[StateEvent], None] | None
        Optional callback invoked on every valid transition.
        Useful for logging, dashboard updates, and DB writes.

    Raises
    ------
    InvalidStateTransition
        When an illegal state transition is attempted.
    """

    def __init__(
        self,
        flow_id: str,
        on_state_change: Optional[Callable[[StateEvent], None]] = None,
    ) -> None:
        self._flow_id         = flow_id
        self._state           = FlowState.NEW
        self._history:    List[StateEvent] = []
        self._lock            = threading.Lock()
        self._on_change       = on_state_change
        self._created_at      = time.time()

        # Record initial NEW state
        self._history.append(StateEvent(FlowState.NEW, FlowState.NEW,
                                         reason="flow created"))
        log.debug("[FSM %s] Initialised → NEW", flow_id[:8])

    # ── Properties ──────────────────────────────────────────────────────────

    @property
    def flow_id(self) -> str:
        """Return the flow identifier."""
        return self._flow_id

    @property
    def current_state(self) -> FlowState:
        """Return the current state (thread-safe)."""
        with self._lock:
            return self._state

    @property
    def state_history(self) -> List[StateEvent]:
        """Return a copy of the full state transition history."""
        with self._lock:
            return list(self._history)

    @property
    def age_seconds(self) -> float:
        """Seconds elapsed since this flow was first detected."""
        return time.time() - self._created_at

    @property
    def is_terminal(self) -> bool:
        """True if the flow has reached COMPLETED or is stuck in ERROR."""
        return self._state in (FlowState.COMPLETED, FlowState.ERROR)

    # ── Core Transition ─────────────────────────────────────────────────────

    def transition(
        self,
        new_state: FlowState,
        reason: str = "",
        metadata: Optional[dict] = None,
    ) -> StateEvent:
        """Attempt a state transition.

        Parameters
        ----------
        new_state : FlowState
        reason : str
            Human-readable reason for this transition (used in logs).
        metadata : dict | None
            Extra context stored with the event (e.g. ML confidence score).

        Returns
        -------
        StateEvent
            The recorded transition event.

        Raises
        ------
        InvalidStateTransition
            When the requested transition is not in the valid transition table.
        """
        with self._lock:
            current = self._state
            allowed = _VALID_TRANSITIONS.get(current, set())

            if new_state not in allowed:
                raise InvalidStateTransition(
                    f"Flow {self._flow_id[:8]}: "
                    f"illegal transition {current.name} → {new_state.name}. "
                    f"Allowed: {[s.name for s in allowed]}"
                )

            event = StateEvent(
                from_state=current,
                to_state=new_state,
                reason=reason,
                metadata=metadata or {},
            )
            self._state = new_state
            self._history.append(event)

        log.debug(
            "[FSM %s] %s → %s | %s",
            self._flow_id[:8], current.name, new_state.name, reason or "—",
        )

        if self._on_change:
            try:
                self._on_change(event)
            except Exception as exc:  # Never let callback crash the FSM
                log.error("[FSM] on_state_change callback failed: %s", exc)

        return event

    # ── Convenience Transition Methods ──────────────────────────────────────

    def mark_detected(self, switch_id: str = "") -> StateEvent:
        """Transition to DETECTED after Packet-In."""
        return self.transition(FlowState.DETECTED,
                               reason="Packet-In received",
                               metadata={"switch_id": switch_id})

    def mark_collecting(self) -> StateEvent:
        """Transition to COLLECTING when stats polling starts."""
        return self.transition(FlowState.COLLECTING, reason="Stats poll started")

    def mark_predicting(self) -> StateEvent:
        """Transition to PREDICTING when ML classifier is invoked."""
        return self.transition(FlowState.PREDICTING, reason="ML prediction started")

    def mark_qos_assigned(
        self,
        predicted_class: str,
        confidence: float,
        priority: int,
        queue_id: int,
    ) -> StateEvent:
        """Transition to QOS_ASSIGNED with full prediction metadata."""
        return self.transition(
            FlowState.QOS_ASSIGNED,
            reason=f"Predicted: {predicted_class} ({confidence:.2%})",
            metadata={
                "predicted_class": predicted_class,
                "confidence":       confidence,
                "priority":         priority,
                "queue_id":         queue_id,
            },
        )

    def mark_flowmod_installed(self, switch_id: str = "") -> StateEvent:
        """Transition to FLOWMOD_INSTALLED after FlowMod ACK."""
        return self.transition(FlowState.FLOWMOD_INSTALLED,
                               reason="FlowMod installed",
                               metadata={"switch_id": switch_id})

    def mark_monitoring(self) -> StateEvent:
        """Transition to MONITORING once flow is stable."""
        return self.transition(FlowState.MONITORING, reason="Flow is active")

    def mark_completed(self, reason: str = "flow removed") -> StateEvent:
        """Transition to COMPLETED (terminal state)."""
        return self.transition(FlowState.COMPLETED, reason=reason)

    def mark_error(self, reason: str = "unspecified error") -> StateEvent:
        """Transition to ERROR state."""
        return self.transition(FlowState.ERROR, reason=reason)

    def retry_from_error(self) -> StateEvent:
        """Retry from ERROR → COLLECTING (re-poll stats)."""
        return self.transition(FlowState.COLLECTING,
                               reason="Retry after error")

    # ── State Table Report ───────────────────────────────────────────────────

    def summary(self) -> dict:
        """Return a serializable summary of this flow's FSM state.

        Returns
        -------
        dict
            Suitable for JSON serialization and dashboard display.
        """
        with self._lock:
            return {
                "flow_id":      self._flow_id,
                "current_state": self._state.name,
                "age_sec":       round(self.age_seconds, 2),
                "transitions":   len(self._history),
                "history": [
                    {
                        "from":      e.from_state.name,
                        "to":        e.to_state.name,
                        "timestamp": e.timestamp,
                        "reason":    e.reason,
                    }
                    for e in self._history
                ],
            }


# ─────────────────────────────────────────────────────────────────────────────
# Flow Registry
# ─────────────────────────────────────────────────────────────────────────────

class FlowRegistry:
    """Thread-safe registry mapping flow IDs to their state machines.

    Provides:
      - Lazy creation of FSMs on first flow detection
      - Bulk queries (by state, by age)
      - Automatic cleanup of completed/old flows
    """

    def __init__(
        self,
        max_flows:    int = 10_000,
        cleanup_age:  float = 300.0,   # Remove completed flows after 5 min
        on_state_change: Optional[Callable[[StateEvent], None]] = None,
    ) -> None:
        self._flows:          Dict[str, FlowStateMachine] = {}
        self._lock            = threading.Lock()
        self._max_flows       = max_flows
        self._cleanup_age     = cleanup_age
        self._on_state_change = on_state_change

    def get_or_create(self, flow_id: str) -> FlowStateMachine:
        """Return existing FSM or create a new one for *flow_id*."""
        with self._lock:
            if flow_id not in self._flows:
                if len(self._flows) >= self._max_flows:
                    self._evict_oldest()
                fsm = FlowStateMachine(flow_id, self._on_state_change)
                self._flows[flow_id] = fsm
                log.debug("FlowRegistry: created FSM for %s", flow_id[:8])
            return self._flows[flow_id]

    def get(self, flow_id: str) -> Optional[FlowStateMachine]:
        """Return FSM for *flow_id* or None if not found."""
        with self._lock:
            return self._flows.get(flow_id)

    def get_by_state(self, state: FlowState) -> List[FlowStateMachine]:
        """Return all FSMs currently in *state*."""
        with self._lock:
            return [fsm for fsm in self._flows.values()
                    if fsm.current_state == state]

    def remove(self, flow_id: str) -> None:
        """Remove FSM from registry."""
        with self._lock:
            self._flows.pop(flow_id, None)

    def cleanup_completed(self) -> int:
        """Remove FSMs that are COMPLETED and older than cleanup_age.

        Returns
        -------
        int
            Number of FSMs removed.
        """
        with self._lock:
            to_remove = [
                fid for fid, fsm in self._flows.items()
                if fsm.is_terminal and fsm.age_seconds > self._cleanup_age
            ]
            for fid in to_remove:
                del self._flows[fid]
            if to_remove:
                log.info("FlowRegistry: cleaned up %d completed flows",
                         len(to_remove))
            return len(to_remove)

    def _evict_oldest(self) -> None:
        """Evict the oldest completed flow to make room (LRU-like)."""
        terminals = [(fid, fsm.age_seconds) for fid, fsm in self._flows.items()
                     if fsm.is_terminal]
        if terminals:
            oldest = max(terminals, key=lambda x: x[1])[0]
            del self._flows[oldest]
        else:
            # No terminal flows — evict the oldest by creation time
            oldest = max(self._flows.keys(),
                         key=lambda fid: self._flows[fid].age_seconds)
            del self._flows[oldest]

    @property
    def count(self) -> int:
        """Total number of tracked flows."""
        with self._lock:
            return len(self._flows)

    def summary_all(self) -> List[dict]:
        """Return summary dicts for all tracked flows."""
        with self._lock:
            return [fsm.summary() for fsm in self._flows.values()]


# ─────────────────────────────────────────────────────────────────────────────
# Exceptions
# ─────────────────────────────────────────────────────────────────────────────

class InvalidStateTransition(Exception):
    """Raised when an illegal FSM transition is attempted."""


# ─────────────────────────────────────────────────────────────────────────────
# State Transition Table (for documentation / report)
# ─────────────────────────────────────────────────────────────────────────────

TRANSITION_TABLE: List[Tuple[str, str, str, str]] = [
    # (From,               To,                  Trigger,              Condition)
    ("NEW",               "DETECTED",           "Packet-In event",   "Always"),
    ("DETECTED",          "COLLECTING",         "Stats request sent", "Always"),
    ("COLLECTING",        "PREDICTING",         "Stats reply received","Features complete"),
    ("PREDICTING",        "QOS_ASSIGNED",       "Prediction done",   "confidence ≥ 0.60"),
    ("PREDICTING",        "ERROR",              "Prediction done",   "confidence < 0.60"),
    ("QOS_ASSIGNED",      "FLOWMOD_INSTALLED",  "FlowMod sent",      "Switch ACK received"),
    ("QOS_ASSIGNED",      "ERROR",              "FlowMod sent",      "Timeout / OFPERR"),
    ("FLOWMOD_INSTALLED", "MONITORING",         "BarrierReply",      "Always"),
    ("MONITORING",        "COLLECTING",         "Poll tick (2s)",    "Flow still active"),
    ("MONITORING",        "COMPLETED",          "Flow removed",      "idle/hard timeout"),
    ("ERROR",             "COLLECTING",         "Retry timer",       "retries < 3"),
    ("ERROR",             "COMPLETED",          "Retry limit",       "retries ≥ 3"),
    ("*",                 "ERROR",              "Exception raised",  "Any unhandled error"),
]


if __name__ == "__main__":
    # ── Self-test ─────────────────────────────────────────────────────────
    print("FlowStateMachine self-test")
    print("=" * 50)

    events_log = []
    fsm = FlowStateMachine("test_flow_0001",
                            on_state_change=lambda e: events_log.append(e))

    fsm.mark_detected(switch_id="0x0001")
    fsm.mark_collecting()
    fsm.mark_predicting()
    fsm.mark_qos_assigned("voip", 0.92, 65535, 0)
    fsm.mark_flowmod_installed("0x0001")
    fsm.mark_monitoring()
    fsm.mark_completed("idle timeout")

    print(f"  Final state     : {fsm.current_state.name}")
    print(f"  Transitions     : {len(fsm.state_history)}")
    print(f"  Callback events : {len(events_log)}")
    print()

    # Invalid transition test
    try:
        fsm2 = FlowStateMachine("bad_flow")
        fsm2.transition(FlowState.FLOWMOD_INSTALLED)
    except InvalidStateTransition as exc:
        print(f"  InvalidStateTransition caught: ✅")
        print(f"  {exc}")

    # Registry test
    registry = FlowRegistry()
    for i in range(5):
        fid = f"flow_{i:04d}"
        f = registry.get_or_create(fid)
        f.mark_detected("0x0001")
        f.mark_collecting()

    print(f"\n  Registry size   : {registry.count}")
    collecting = registry.get_by_state(FlowState.COLLECTING)
    print(f"  COLLECTING flows: {len(collecting)}")
    print("\n✅ FlowStateMachine self-test complete.")
