import json
from pathlib import Path
from src.providers.stripe_normalizer import normalize_stripe_event

FIXTURE = json.loads(Path("fixtures/stripe_deprecation_event.json").read_text())

def test_normalize_stripe_deprecation_event():
    event = normalize_stripe_event(FIXTURE)

    assert event.provider == "stripe"
    assert event.event_id == "evt_1NxYzABC123"
    assert event.change_type == "deprecated"
    assert event.api_construct == "stripe.charges.create"
    assert event.old_pattern == "stripe.charges.create"
    assert event.new_pattern == "stripe.paymentIntents.create"
    assert event.raw_payload == FIXTURE
