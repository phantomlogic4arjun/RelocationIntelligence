import asyncio
import json
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    Header,
    HTTPException,
    Query,
    Request,
    status,
)
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from relocation_intelligence.application.investigation_events import (
    InvestigationActorType,
    InvestigationEventType,
    InvestigationNotFoundError,
    create_event,
    get_events_after,
)
from relocation_intelligence.infrastructure.database.dependencies import get_db
from relocation_intelligence.infrastructure.database.models import (
    Assessment,
    InvestigationEvent,
)
from relocation_intelligence.infrastructure.database.session import (
    get_session_factory,
)
from relocation_intelligence.orchestration.service import run_investigation

router = APIRouter(prefix="/investigations", tags=["investigations"])

DatabaseSession = Annotated[Session, Depends(get_db)]


class InvestigationCreate(BaseModel):
    question: str = Field(min_length=1, max_length=10000)
    name: str | None = Field(default=None, max_length=200)
    context: dict = Field(default_factory=dict)


class InvestigationMessageCreate(BaseModel):
    message: str = Field(min_length=1, max_length=10000)
    context: dict | None = None


class InvestigationRunRequest(BaseModel):
    provider: str | None = Field(default=None, pattern=r"^(ollama|openrouter)$")
    model: str | None = Field(default=None, min_length=1, max_length=300)


class InvestigationEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    event_type: str
    actor_type: str
    actor_name: str
    recipient: str | None
    message: str
    reason: str | None
    payload: dict
    created_at: datetime


class InvestigationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str | None
    description: str | None
    status: str
    input_json: dict
    created_at: datetime
    events: list[InvestigationEventResponse] = Field(default_factory=list)


class InvestigationListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str | None
    description: str | None
    status: str
    created_at: datetime


class InvestigationListResponse(BaseModel):
    items: list[InvestigationListItem]
    total: int
    limit: int
    offset: int


@router.post(
    "",
    response_model=InvestigationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_investigation(
    data: InvestigationCreate,
    session: DatabaseSession,
) -> InvestigationResponse:
    question = data.question.strip()
    if not question:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="The investigation question cannot be blank.",
        )

    investigation = Assessment(
        name=data.name or question[:200],
        description=question,
        status="draft",
        input_json=data.context,
    )

    session.add(investigation)
    session.flush()

    initial_event = create_event(
        session,
        assessment_id=investigation.id,
        event_type=InvestigationEventType.MESSAGE,
        actor_type=InvestigationActorType.HUMAN,
        actor_name="user",
        message=question,
        reason="Initial investigation request",
        payload={"context": data.context},
    )

    session.commit()
    session.refresh(investigation)
    session.refresh(initial_event)

    return InvestigationResponse(
        id=investigation.id,
        name=investigation.name,
        description=investigation.description,
        status=investigation.status,
        input_json=investigation.input_json,
        created_at=investigation.created_at,
        events=[InvestigationEventResponse.model_validate(initial_event)],
    )


@router.get("", response_model=InvestigationListResponse)
def list_investigations(
    session: DatabaseSession,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> InvestigationListResponse:
    total = session.scalar(select(func.count()).select_from(Assessment)) or 0

    items = session.scalars(
        select(Assessment)
        .order_by(Assessment.created_at.desc(), Assessment.id)
        .limit(limit)
        .offset(offset)
    ).all()

    return InvestigationListResponse(
        items=[InvestigationListItem.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/{investigation_id}/messages",
    response_model=InvestigationEventResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_investigation_message(
    investigation_id: UUID,
    data: InvestigationMessageCreate,
    session: DatabaseSession,
) -> InvestigationEventResponse:
    message = data.message.strip()
    if not message:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="The message cannot be blank.",
        )

    investigation = session.get(Assessment, investigation_id)
    if investigation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Investigation not found.",
        )

    if investigation.status in {"queued", "running", "completed"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This investigation cannot accept a follow-up message in its current state.",
        )

    if data.context is not None:
        investigation.input_json = {
            **(investigation.input_json or {}),
            **data.context,
        }

    try:
        event = create_event(
            session,
            assessment_id=investigation_id,
            event_type=InvestigationEventType.MESSAGE,
            actor_type=InvestigationActorType.HUMAN,
            actor_name="user",
            message=message,
            reason="Follow-up from the human investigator",
        )
    except InvestigationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Investigation not found.",
        ) from exc

    if investigation.status in {"awaiting_review", "failed"}:
        investigation.status = "draft"

    session.commit()
    session.refresh(event)
    return InvestigationEventResponse.model_validate(event)


class InvestigationRunResponse(BaseModel):
    id: UUID
    status: str
    message: str


@router.post(
    "/{investigation_id}/run",
    response_model=InvestigationRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def start_investigation(
    investigation_id: UUID,
    data: InvestigationRunRequest,
    background_tasks: BackgroundTasks,
    session: DatabaseSession,
) -> InvestigationRunResponse:
    investigation = session.get(Assessment, investigation_id)

    if investigation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Investigation not found.",
        )

    if investigation.status in {"queued", "running", "awaiting_review", "completed"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Investigation cannot be started from status '{investigation.status}'.",
        )

    investigation.status = "queued"
    create_event(
        session,
        assessment_id=investigation_id,
        event_type=InvestigationEventType.STATUS,
        actor_type=InvestigationActorType.HUMAN,
        actor_name="user",
        message="Investigation execution requested.",
        reason="Human initiated the investigation",
        payload={"status": "queued"},
    )
    session.commit()

    background_tasks.add_task(
        run_investigation,
        investigation_id,
        data.provider,
        data.model,
    )

    return InvestigationRunResponse(
        id=investigation_id,
        status="queued",
        message="Investigation queued for execution.",
    )


@router.get("/{investigation_id}", response_model=InvestigationResponse)
def get_investigation(
    investigation_id: UUID,
    session: DatabaseSession,
) -> InvestigationResponse:
    investigation = session.get(Assessment, investigation_id)

    if investigation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Investigation not found.",
        )

    events = session.scalars(
        select(InvestigationEvent)
        .where(InvestigationEvent.assessment_id == investigation_id)
        .order_by(
            InvestigationEvent.created_at,
            InvestigationEvent.id,
        )
    ).all()

    return InvestigationResponse(
        id=investigation.id,
        name=investigation.name,
        description=investigation.description,
        status=investigation.status,
        input_json=investigation.input_json,
        created_at=investigation.created_at,
        events=[InvestigationEventResponse.model_validate(event) for event in events],
    )


@router.get(
    "/{investigation_id}/events",
    response_model=list[InvestigationEventResponse],
)
def list_investigation_events(
    investigation_id: UUID,
    session: DatabaseSession,
    after_id: UUID | None = None,
) -> list[InvestigationEventResponse]:
    try:
        events = get_events_after(session, investigation_id, after_id)
    except InvestigationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Investigation not found.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return [InvestigationEventResponse.model_validate(event) for event in events]


@router.get("/{investigation_id}/stream")
async def stream_investigation_events(
    investigation_id: UUID,
    request: Request,
    after_id: UUID | None = None,
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
) -> StreamingResponse:
    cursor_id = after_id
    if last_event_id:
        try:
            cursor_id = UUID(last_event_id)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid Last-Event-ID header.",
            ) from exc

    try:
        with get_session_factory()() as validation_session:
            get_events_after(validation_session, investigation_id, cursor_id)
    except InvestigationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Investigation not found.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    async def generate() -> AsyncIterator[str]:
        last_id = cursor_id

        while not await request.is_disconnected():
            with get_session_factory()() as polling_session:
                events = get_events_after(
                    polling_session,
                    investigation_id,
                    last_id,
                )
                serialized_events = [
                    InvestigationEventResponse.model_validate(event).model_dump(mode="json")
                    for event in events
                ]

            if serialized_events:
                for event in serialized_events:
                    last_id = UUID(event["id"])
                    yield (
                        f"id: {event['id']}\n"
                        "event: investigation_event\n"
                        f"data: {json.dumps(event, separators=(',', ':'))}\n\n"
                    )
            else:
                yield ": keep-alive\n\n"

            await asyncio.sleep(1)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
