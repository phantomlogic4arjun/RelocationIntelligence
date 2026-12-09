from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from relocation_intelligence.infrastructure.database.models import (
    Assessment,
    InvestigationEvent,
)


class InvestigationEventType(StrEnum):
    MESSAGE = "message"
    ASSIGNMENT = "assignment"
    EVIDENCE_REQUEST = "evidence_request"
    EVIDENCE_RESPONSE = "evidence_response"
    EVALUATION = "evaluation"
    CHALLENGE = "challenge"
    REASONING_SUMMARY = "reasoning_summary"
    DECISION = "decision"
    STATUS = "status"
    SUMMARY = "summary"


class InvestigationActorType(StrEnum):
    HUMAN = "human"
    ORCHESTRATOR = "orchestrator"
    AGENT = "agent"
    SYSTEM = "system"


class InvestigationNotFoundError(Exception):
    pass


def create_event(
    session: Session,
    *,
    assessment_id: UUID,
    event_type: InvestigationEventType,
    actor_type: InvestigationActorType,
    actor_name: str,
    message: str,
    recipient: str | None = None,
    reason: str | None = None,
    payload: dict | None = None,
) -> InvestigationEvent:
    assessment = session.get(Assessment, assessment_id)
    if assessment is None:
        raise InvestigationNotFoundError("Investigation not found")

    actor_name = actor_name.strip()
    message = message.strip()

    if not actor_name:
        raise ValueError("Actor name cannot be blank")
    if len(actor_name) > 100:
        raise ValueError("Actor name cannot exceed 100 characters")
    if not message:
        raise ValueError("Event message cannot be blank")

    if recipient is not None:
        recipient = recipient.strip() or None
        if recipient is not None and len(recipient) > 100:
            raise ValueError("Recipient cannot exceed 100 characters")

    event = InvestigationEvent(
        assessment_id=assessment_id,
        event_type=event_type.value,
        actor_type=actor_type.value,
        actor_name=actor_name,
        recipient=recipient,
        message=message,
        reason=reason.strip() if reason else None,
        payload=payload if payload is not None else {},
        created_at=datetime.now(UTC),
    )

    session.add(event)
    session.flush()

    return event


def get_events(
    session: Session,
    assessment_id: UUID,
) -> list[InvestigationEvent]:
    assessment = session.get(Assessment, assessment_id)
    if assessment is None:
        raise InvestigationNotFoundError("Investigation not found")

    statement = (
        select(InvestigationEvent)
        .where(InvestigationEvent.assessment_id == assessment_id)
        .order_by(
            InvestigationEvent.created_at,
            InvestigationEvent.id,
        )
    )

    return list(session.scalars(statement))


def get_events_after(
    session: Session,
    assessment_id: UUID,
    after_id: UUID | None = None,
) -> list[InvestigationEvent]:
    assessment = session.get(Assessment, assessment_id)
    if assessment is None:
        raise InvestigationNotFoundError("Investigation not found")

    statement = select(InvestigationEvent).where(InvestigationEvent.assessment_id == assessment_id)

    if after_id is not None:
        cursor = session.get(InvestigationEvent, after_id)
        if cursor is None or cursor.assessment_id != assessment_id:
            raise ValueError("Event cursor does not belong to this investigation")

        statement = statement.where(
            or_(
                InvestigationEvent.created_at > cursor.created_at,
                and_(
                    InvestigationEvent.created_at == cursor.created_at,
                    InvestigationEvent.id > cursor.id,
                ),
            )
        )

    statement = statement.order_by(
        InvestigationEvent.created_at,
        InvestigationEvent.id,
    )
    return list(session.scalars(statement))
