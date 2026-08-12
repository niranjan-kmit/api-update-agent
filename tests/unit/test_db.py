from sqlalchemy import select
from src.storage.db import get_engine, init_db, get_session
from src.storage.models import ApiChange


def test_create_and_query_api_change():
    engine = get_engine("sqlite:///:memory:")
    init_db(engine)
    session = get_session(engine)

    change = ApiChange(
        provider="stripe",
        event_id="evt_123",
        payload={"type": "deprecation"},
        status="received",
        remediation_id="rem_abc",
    )
    session.add(change)
    session.commit()

    result = session.execute(select(ApiChange).where(ApiChange.event_id == "evt_123")).scalar_one()
    assert result.provider == "stripe"
    assert result.status == "received"
    assert result.payload == {"type": "deprecation"}
