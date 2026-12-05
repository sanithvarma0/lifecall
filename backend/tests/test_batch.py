"""Tests for the batch's pure parts. The full flow is run live by scripts/run_batch.py."""

from __future__ import annotations

from backend.batch import BatchState, sip_failure, spoken_need
from backend.settings import get_settings


def test_the_caller_hears_the_need_in_words() -> None:
    need = {"group": "O-", "component": "PRBC", "units": 2}
    assert spoken_need(need, get_settings()) == {"group": "O negative", "component": "packed red blood cells",
                                                 "units": "2"}


def test_an_unanswered_sip_call_is_busy_no_answer_or_failed() -> None:
    assert sip_failure(Exception("sip status 486: Busy Here")) == "busy"
    assert sip_failure(Exception("ringing timeout")) == "no_answer"
    assert sip_failure(Exception("sip status 480 Temporarily Unavailable")) == "no_answer"
    assert sip_failure(Exception("sip status 503 trunk error")) == "failed"


def test_the_stop_rule_fires_at_the_configured_number_of_confirmations() -> None:
    settings = get_settings()
    state = BatchState("r_1", {}, "te", settings, lk=None, on_event=lambda *_: None)
    limit = settings.raw["batch"]["stop_after_confirmed"]
    state.confirmed = limit - 1
    assert not state.stopped
    state.confirmed = limit
    assert state.stopped
