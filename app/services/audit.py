import uuid

from sqlalchemy.orm import Session

from app.models import AuditLog


def record(
    db: Session,
    actor: str,
    action: str,
    subject_type: str,
    subject_id: uuid.UUID,
    changes: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            actor=actor,
            action=action,
            subject_type=subject_type,
            subject_id=subject_id,
            changes=changes or {},
        )
    )
