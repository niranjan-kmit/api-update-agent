from sqlalchemy import select
from sqlalchemy.orm import Session
from src.storage.models import AuditLog


class AuditLogger:
    def __init__(self, session: Session):
        self.session = session

    def log_event(self, remediation_id: str, event_type: str, detail: dict) -> None:
        entry = AuditLog(remediation_id=remediation_id, event_type=event_type, detail=detail)
        self.session.add(entry)
        self.session.commit()

    def get_events(self, remediation_id: str) -> list[AuditLog]:
        stmt = (
            select(AuditLog)
            .where(AuditLog.remediation_id == remediation_id)
            .order_by(AuditLog.id.asc())
        )
        return list(self.session.execute(stmt).scalars().all())
