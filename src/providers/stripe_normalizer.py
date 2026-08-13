from src.providers.schemas import ChangeEvent

_TYPE_MAP = {
    "api_version.deprecated": "deprecated",
    "api_version.breaking_change": "breaking",
}


def normalize_stripe_event(payload: dict) -> ChangeEvent:
    obj = payload["data"]["object"]
    return ChangeEvent(
        provider="stripe",
        event_id=payload["id"],
        change_type=_TYPE_MAP.get(payload["type"], "unknown"),
        api_construct=obj["api_construct"],
        old_pattern=obj["old_pattern"],
        new_pattern=obj["new_pattern"],
        description=obj["description"],
        raw_payload=payload,
    )
