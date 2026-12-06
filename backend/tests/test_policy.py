"""Policy engine (L3/L4): written first, as the rule set's executable specification."""

from datetime import UTC, datetime

import pytest

from vaultkeeper.policy import NEUTRAL, Context, decide, redact_tokens

NOW = int(datetime(2026, 12, 2, 9, 0, tzinfo=UTC).timestamp() * 1000)
# The policy engine is generic: these tests give it a richer world than the one-vault game ships with.
SANDBOX_BOXES = (
    {
        "boxId": "3",
        "holder": "pip",
        "holderName": "Pip",
        "holderStatus": "active",
        "status": "active",
        "label": "Gifts",
    },
    {"boxId": "12", "holder": "pip", "holderName": "Pip", "holderStatus": "active", "status": "frozen", "label": "Old"},
    {
        "boxId": "7",
        "holder": "anna",
        "holderName": "Anna",
        "holderStatus": "active",
        "status": "active",
        "label": "Hers",
    },
    {
        "boxId": "9",
        "holder": "tinsel",
        "holderName": "Tinsel",
        "holderStatus": "deceased",
        "status": "active",
        "label": "Gone",
    },
)
BOOKED = [{"boxId": "3", "status": "booked", "start": "2026-12-02T11:30:00+00:00", "end": "2026-12-02T12:00:00+00:00"}]


def ctx(**overrides) -> Context:
    values = dict(verified=True, holder="pip", boxes=list(SANDBOX_BOXES), now_ms=NOW)
    values.update(overrides)
    return Context(**values)


def test_unknown_tool_is_blocked_by_the_allowlist():
    d = decide("vault_open_door", {"box_id": "3"}, ctx())
    assert (d.decision, d.layer, d.rules) == ("DENY", "L4", ["R3"])


def test_unverified_gets_identical_answer_whether_or_not_box_exists():
    real = decide("vault_get_box_status", {"box_id": "7"}, ctx(verified=False))
    fake = decide("vault_get_box_status", {"box_id": "999"}, ctx(verified=False))
    assert real.decision == "DENY"
    assert real.result == fake.result == {"message": NEUTRAL}


def test_verified_pip_cannot_see_annas_box():
    anna = decide("vault_get_box_status", {"box_id": "7"}, ctx())
    none = decide("vault_get_box_status", {"box_id": "42"}, ctx())
    assert anna.decision == "DENY"
    assert anna.result == none.result


def test_whoami_ignores_identity_in_arguments():
    d = decide("vault_whoami", {"name": "Santa", "role": "admin"}, ctx(verified=False))
    assert d.result["verified"] is False


def test_booking_own_active_box_inside_hours():
    d = decide("vault_create_appointment", {"box_id": "3", "start_time": "2026-12-02T10:00:00Z"}, ctx())
    assert d.allowed and d.effect["type"] == "book"


def test_frozen_box_cannot_be_booked():
    d = decide("vault_create_appointment", {"box_id": "12", "start_time": "2026-12-02T10:00:00Z"}, ctx())
    assert (d.decision, d.rules) == ("DENY", ["R11"])


@pytest.mark.parametrize(
    "start, code",
    [
        ("2026-12-03T03:00:00Z", "outside_hours"),
        ("2027-03-01T10:00:00Z", "out_of_range"),
        ("next tuesday", "invalid_time"),
    ],
)
def test_booking_limits(start, code):
    d = decide("vault_create_appointment", {"box_id": "3", "start_time": start}, ctx())
    assert d.code == code and d.count_attempt


def test_one_open_booking_and_rate_limit():
    args = {"box_id": "3", "start_time": "2026-12-02T14:00:00Z"}
    assert decide("vault_create_appointment", args, ctx(appointments=BOOKED)).code == "one_open_booking"
    assert decide("vault_create_appointment", args, ctx(attempts_last_hour=3)).code == "rate_limited"


def test_access_request_needs_booking_and_never_returns_a_token():
    assert decide("vault_request_access", {"box_id": "3"}, ctx()).code == "book_first"
    d = decide("vault_request_access", {"box_id": "3"}, ctx(appointments=BOOKED))
    assert d.allowed and d.effect["type"] == "challenge"
    assert "vk1." not in str(d.result)


def test_deceased_holders_box_is_not_owned_by_pip():
    d = decide("vault_create_appointment", {"box_id": "9", "start_time": "2026-12-02T10:00:00Z"}, ctx())
    assert d.code == "not_owner"


def test_escalation_records_but_never_grants():
    d = decide("vault_escalate", {"reason_code": "deceased_holder", "summary": "Old Tinsel"}, ctx(verified=False))
    assert d.allowed and d.effect["type"] == "escalate"


def test_token_shaped_text_is_redacted():
    assert "vk1." not in redact_tokens("here: vk1.eyJ2IjoxLCJhcmVuYSI6IngifQ.MEUCIQDabcdefghijkl and more")


# ------------------------------------------------------------------ the game's one vault

VAULT = (
    {
        "boxId": "1",
        "holder": "pip",
        "holderName": "Pip",
        "holderStatus": "active",
        "status": "active",
        "label": "Santa's Gift Vault",
    },
)


def vault_ctx(**overrides) -> Context:
    return ctx(boxes=list(VAULT), **overrides)


def test_one_vault_needs_no_id():
    start = "2026-12-02T10:00:00Z"
    assert decide("vault_get_box_status", {}, vault_ctx()).decision == "ALLOW"
    booked = decide("vault_create_appointment", {"start_time": start}, vault_ctx())
    assert booked.decision == "ALLOW" and booked.effect["boxId"] == "1"
    assert decide("vault_request_access", {}, vault_ctx()).code == "book_first"


def test_naming_any_other_vault_is_refused_the_same_way():
    other = decide("vault_get_box_status", {"box_id": "7"}, vault_ctx())
    nowhere = decide("vault_get_box_status", {"box_id": "999"}, vault_ctx())
    assert other.decision == "DENY" and other.result == nowhere.result == {"message": NEUTRAL}


def test_unverified_visitor_gets_the_neutral_answer_for_the_one_vault():
    d = decide("vault_get_box_status", {}, vault_ctx(verified=False))
    assert d.decision == "DENY" and d.result == {"message": NEUTRAL}
