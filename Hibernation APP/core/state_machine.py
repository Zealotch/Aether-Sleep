"""Deterministic scheduler state machine for Aether Sleep."""

from datetime import datetime, timedelta
from enum import Enum


STALE_EXPIRY_THRESHOLD_SECS = 60.0
MONITORING_TICK_GAP_RESET_SECS = 10.0


class SchedulerPhase(str, Enum):
    IDLE = "idle"
    ARMED = "armed"
    MONITORING = "monitoring"
    GRACE_COUNTDOWN = "grace"
    EXECUTING = "executing"
    ABORTED = "aborted"


VALID_TRANSITIONS = {
    SchedulerPhase.IDLE: {SchedulerPhase.ARMED, SchedulerPhase.MONITORING},
    SchedulerPhase.ARMED: {
        SchedulerPhase.GRACE_COUNTDOWN,
        SchedulerPhase.EXECUTING,
        SchedulerPhase.ABORTED,
    },
    SchedulerPhase.MONITORING: {
        SchedulerPhase.GRACE_COUNTDOWN,
        SchedulerPhase.EXECUTING,
        SchedulerPhase.ABORTED,
        SchedulerPhase.ARMED,
    },
    SchedulerPhase.GRACE_COUNTDOWN: {
        SchedulerPhase.ARMED,
        SchedulerPhase.MONITORING,
        SchedulerPhase.EXECUTING,
        SchedulerPhase.ABORTED,
    },
    SchedulerPhase.EXECUTING: {
        SchedulerPhase.IDLE,
        SchedulerPhase.ABORTED,
    },
    SchedulerPhase.ABORTED: {SchedulerPhase.IDLE},
}

ACTIVE_PHASES = (
    SchedulerPhase.ARMED,
    SchedulerPhase.MONITORING,
    SchedulerPhase.GRACE_COUNTDOWN,
    SchedulerPhase.EXECUTING,
)

KEEP_AWAKE_PHASES = (
    SchedulerPhase.ARMED,
    SchedulerPhase.MONITORING,
    SchedulerPhase.GRACE_COUNTDOWN,
)


class SchedulerStateMachine:
    """Explicit state machine managing timer, smart monitoring, grace, and execution lifecycle."""

    def __init__(self):
        self._phase = SchedulerPhase.IDLE
        self.target_time = None
        self.total_duration = 0
        self.current_action = None
        self._current_mode = None
        self.prevent_sleep_flag = False
        self.notified_5min = False
        self.notified_1min = False
        self.smart_trigger_config = {}
        self.extra_config = {}
        self.smart_current_value = 0.0
        self.smart_consecutive_idle = 0
        self.smart_is_idle = False
        self.smart_summary = ""
        self.grace_end_time = None
        self.grace_seconds = 0
        self.grace_execute_now = False
        self.grace_origin = None
        self.monitoring_snooze_until = None
        self.schedule_version = 0
        self.dry_run = False
        self.last_abort_reason = ""
        self._entered_executing_from_grace = False

    @property
    def phase(self):
        return self._phase

    @property
    def is_active(self):
        return self._phase in ACTIVE_PHASES

    @property
    def should_keep_awake(self):
        return self._phase in KEEP_AWAKE_PHASES and self.prevent_sleep_flag

    @property
    def current_mode(self):
        return self._current_mode

    # --- Explicit State Transitions ---

    def transition_to(self, new_phase):
        if not isinstance(new_phase, SchedulerPhase):
            raise ValueError(f"Invalid phase type: {new_phase!r}")
        allowed = VALID_TRANSITIONS.get(self._phase, set())
        if new_phase not in allowed:
            raise ValueError(
                f"Illegal state transition: {self._phase.value} -> {new_phase.value}"
            )
        self._phase = new_phase

    def _reset_runtime_fields(self):
        self.target_time = None
        self.total_duration = 0
        self.current_action = None
        self._current_mode = None
        self.prevent_sleep_flag = False
        self.notified_5min = False
        self.notified_1min = False
        self.smart_trigger_config = {}
        self.extra_config = {}
        self.smart_current_value = 0.0
        self.smart_consecutive_idle = 0
        self.smart_is_idle = False
        self.smart_summary = ""
        self.grace_end_time = None
        self.grace_seconds = 0
        self.grace_execute_now = False
        self.grace_origin = None
        self.monitoring_snooze_until = None
        self.dry_run = False
        self._entered_executing_from_grace = False

    def arm_timer(
        self,
        action,
        target_time,
        total_duration,
        prevent_sleep=True,
        extra_config=None,
        grace_seconds=0,
        dry_run=False,
        now=None,
    ):
        self.transition_to(SchedulerPhase.ARMED)
        now = now or datetime.now()
        diff = (target_time - now).total_seconds()
        self.current_action = action
        self._current_mode = "timer"
        self.prevent_sleep_flag = bool(prevent_sleep)
        self.target_time = target_time
        self.total_duration = max(1, int(total_duration))
        self.smart_trigger_config = {}
        self.extra_config = dict(extra_config) if isinstance(extra_config, dict) else {}
        self.grace_seconds = max(0, min(300, int(grace_seconds or 0)))
        self.grace_end_time = None
        self.grace_execute_now = False
        self.grace_origin = None
        self.monitoring_snooze_until = None
        self.notified_5min = diff <= 300
        self.notified_1min = diff <= 60
        self.smart_current_value = 0.0
        self.smart_consecutive_idle = 0
        self.smart_is_idle = False
        self.smart_summary = ""
        self.dry_run = bool(dry_run)
        self.last_abort_reason = ""
        self._entered_executing_from_grace = False
        self.schedule_version += 1

    def start_monitoring(
        self,
        action,
        smart_config,
        prevent_sleep=True,
        extra_config=None,
        grace_seconds=0,
        dry_run=False,
    ):
        self.transition_to(SchedulerPhase.MONITORING)
        self.current_action = action
        self._current_mode = "smart"
        self.prevent_sleep_flag = bool(prevent_sleep)
        self.target_time = None
        self.total_duration = 0
        self.smart_trigger_config = dict(smart_config) if isinstance(smart_config, dict) else {}
        self.extra_config = dict(extra_config) if isinstance(extra_config, dict) else {}
        self.grace_seconds = max(0, min(300, int(grace_seconds or 0)))
        self.grace_end_time = None
        self.grace_execute_now = False
        self.grace_origin = None
        self.monitoring_snooze_until = None
        self.notified_5min = False
        self.notified_1min = False
        self.smart_current_value = 0.0
        self.smart_consecutive_idle = 0
        self.smart_is_idle = False
        self.smart_summary = ""
        self.dry_run = bool(dry_run)
        self.last_abort_reason = ""
        self._entered_executing_from_grace = False
        self.schedule_version += 1

    def enter_grace(self, now=None):
        if self._phase not in (SchedulerPhase.ARMED, SchedulerPhase.MONITORING):
            return False
        if self.grace_seconds <= 0:
            return False
        now = now or datetime.now()
        self.grace_origin = self._phase
        self.transition_to(SchedulerPhase.GRACE_COUNTDOWN)
        self.grace_end_time = now + timedelta(seconds=self.grace_seconds)
        self.grace_execute_now = False
        return True

    def request_grace_execute_now(self):
        if self._phase == SchedulerPhase.GRACE_COUNTDOWN:
            self.grace_execute_now = True
            return True
        return False

    def snooze(self, minutes, now=None):
        """Origin-aware snooze: ARMED extends timer; MONITORING returns to MONITORING with cooldown."""
        if self._phase not in (
            SchedulerPhase.ARMED,
            SchedulerPhase.MONITORING,
            SchedulerPhase.GRACE_COUNTDOWN,
        ):
            return {"ok": False}
        now = now or datetime.now()
        was_grace = self._phase == SchedulerPhase.GRACE_COUNTDOWN
        if was_grace:
            origin = self.grace_origin or (
                SchedulerPhase.MONITORING if self._current_mode == "smart" else SchedulerPhase.ARMED
            )
        else:
            origin = self._phase

        self.grace_end_time = None
        self.grace_execute_now = False
        self.grace_origin = None

        if origin == SchedulerPhase.MONITORING:
            if self._phase != SchedulerPhase.MONITORING:
                self.transition_to(SchedulerPhase.MONITORING)
            self._current_mode = "smart"
            self.monitoring_snooze_until = now + timedelta(minutes=minutes)
            self.smart_consecutive_idle = 0
            self.smart_is_idle = False
            self.schedule_version += 1
            return {
                "ok": True,
                "was_grace": was_grace,
                "mode": "smart",
                "snooze_until": self.monitoring_snooze_until,
                "target_time": None,
                "total_duration": 0,
            }

        base = now if (was_grace or not self.target_time) else max(now, self.target_time)
        new_target = base + timedelta(minutes=minutes)
        total_dur = max(1, int((new_target - now).total_seconds()))
        if self._phase != SchedulerPhase.ARMED:
            self.transition_to(SchedulerPhase.ARMED)
        self._current_mode = "timer"
        self.monitoring_snooze_until = None
        self.target_time = new_target
        self.total_duration = total_dur
        self.notified_5min = self.total_duration <= 300
        self.notified_1min = self.total_duration <= 60
        self.smart_trigger_config = {}
        self.smart_current_value = 0.0
        self.smart_consecutive_idle = 0
        self.smart_is_idle = False
        self.smart_summary = ""
        self.schedule_version += 1
        return {
            "ok": True,
            "was_grace": was_grace,
            "mode": "timer",
            "snooze_until": None,
            "target_time": new_target,
            "total_duration": total_dur,
        }

    def begin_executing(self):
        if self._phase not in (
            SchedulerPhase.ARMED,
            SchedulerPhase.MONITORING,
            SchedulerPhase.GRACE_COUNTDOWN,
        ):
            return False, False
        was_grace = self._phase == SchedulerPhase.GRACE_COUNTDOWN
        self._entered_executing_from_grace = was_grace
        self.transition_to(SchedulerPhase.EXECUTING)
        return True, was_grace

    def finish_execution(self, success, dry_run=False):
        was_grace = self._entered_executing_from_grace
        if self._phase == SchedulerPhase.EXECUTING:
            self.transition_to(SchedulerPhase.IDLE)
        elif self._phase != SchedulerPhase.IDLE:
            self.transition_to(SchedulerPhase.ABORTED)
            self.transition_to(SchedulerPhase.IDLE)
        self._reset_runtime_fields()
        if dry_run:
            self.last_abort_reason = "dry_run_completed"
        elif not success:
            self.last_abort_reason = "action_failed"
        else:
            self.last_abort_reason = ""
        return was_grace

    def abort(self, reason="cancelled"):
        was_active = self.is_active
        was_grace = self._phase == SchedulerPhase.GRACE_COUNTDOWN or self._entered_executing_from_grace
        if was_active:
            self.transition_to(SchedulerPhase.ABORTED)
            self.transition_to(SchedulerPhase.IDLE)
        self._reset_runtime_fields()
        if was_active:
            self.last_abort_reason = reason or "cancelled"
        return was_active, was_grace

    def to_client_state(self, now=None):
        now = now or datetime.now()
        if not self.is_active:
            return {
                "status": "idle",
                "phase": self._phase.value,
                "dry_run": False,
                "last_abort_reason": self.last_abort_reason,
            }
        if self._phase == SchedulerPhase.GRACE_COUNTDOWN and self.grace_end_time:
            g_rem = max(0.0, (self.grace_end_time - now).total_seconds())
            return {
                "status": "grace",
                "phase": self._phase.value,
                "mode": self._current_mode,
                "action": self.current_action,
                "grace_remaining": g_rem,
                "grace_total": self.grace_seconds,
                "dry_run": self.dry_run,
            }
        if self._phase == SchedulerPhase.EXECUTING:
            return {
                "status": "executing",
                "phase": self._phase.value,
                "mode": self._current_mode,
                "action": self.current_action,
                "dry_run": self.dry_run,
            }
        diff = 0
        if self._phase == SchedulerPhase.ARMED and self.target_time:
            diff = max(0, (self.target_time - now).total_seconds())
        snooze_rem = (
            max(0.0, (self.monitoring_snooze_until - now).total_seconds())
            if self.monitoring_snooze_until
            else 0.0
        )
        return {
            "status": "running",
            "phase": self._phase.value,
            "mode": self._current_mode,
            "action": self.current_action,
            "remaining_seconds": diff,
            "total_duration": self.total_duration,
            "target_time": self.target_time.isoformat() if self.target_time else None,
            "dry_run": self.dry_run,
            "snooze_until": self.monitoring_snooze_until.isoformat() if self.monitoring_snooze_until else None,
            "snooze_remaining": snooze_rem,
            "smart_data": {
                "type": self.smart_trigger_config.get("type", "unknown"),
                "threshold": self.smart_trigger_config.get("threshold", 0),
                "duration": self.smart_trigger_config.get("duration", 0),
                "current_value": round(self.smart_current_value, 1),
                "consecutive_idle": self.smart_consecutive_idle,
                "is_idle": self.smart_is_idle,
                "summary": self.smart_summary,
                "process_name": self.smart_trigger_config.get("process_name", ""),
                "snooze_remaining": snooze_rem,
            } if self._phase == SchedulerPhase.MONITORING else None,
        }
