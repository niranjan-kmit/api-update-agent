from src.storage.db import get_engine, init_db, get_session
from src.storage.audit import AuditLogger


def test_log_and_retrieve_events():
    engine = get_engine("sqlite:///:memory:")
    init_db(engine)
    session = get_session(engine)
    audit = AuditLogger(session)

    audit.log_event("rem_1", "webhook_received", {"provider": "stripe"})
    audit.log_event("rem_1", "pr_created", {"pr_url": "https://github.com/x/y/pull/1"})
    audit.log_event("rem_2", "webhook_received", {"provider": "stripe"})

    events = audit.get_events("rem_1")
    assert len(events) == 2
    assert events[0].event_type == "webhook_received"
    assert events[1].detail["pr_url"] == "https://github.com/x/y/pull/1"
