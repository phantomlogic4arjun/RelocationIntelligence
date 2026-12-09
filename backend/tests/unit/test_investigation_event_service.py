import unittest
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from relocation_intelligence.application.investigation_events import (
    InvestigationActorType,
    InvestigationEventType,
    InvestigationNotFoundError,
    create_event,
    get_events,
    get_events_after,
)
from relocation_intelligence.infrastructure.database import models
from relocation_intelligence.infrastructure.database.base import Base


class InvestigationEventServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.session_factory = sessionmaker(
            bind=self.engine,
            expire_on_commit=False,
        )
        self.session = self.session_factory()

        self.assessment = models.Assessment(
            name="Test investigation",
            description="Test question",
            status="draft",
            input_json={},
        )
        self.session.add(self.assessment)
        self.session.flush()

    def tearDown(self) -> None:
        self.session.close()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def test_create_event_persists_structured_agent_message(self) -> None:
        event = create_event(
            self.session,
            assessment_id=self.assessment.id,
            event_type=InvestigationEventType.MESSAGE,
            actor_type=InvestigationActorType.AGENT,
            actor_name="climate_agent",
            recipient="orchestrator",
            message="Climate evidence retrieved.",
            reason="Responding to the orchestrator's evidence request",
            payload={"records_found": 12},
        )

        self.session.commit()

        self.assertIsNotNone(event.id)
        self.assertEqual(event.event_type, "message")
        self.assertEqual(event.actor_type, "agent")
        self.assertEqual(event.actor_name, "climate_agent")
        self.assertEqual(event.recipient, "orchestrator")
        self.assertEqual(event.payload, {"records_found": 12})

        retrieved = get_events(self.session, self.assessment.id)
        self.assertEqual(len(retrieved), 1)
        self.assertEqual(retrieved[0].message, "Climate evidence retrieved.")

    def test_create_event_rejects_blank_message(self) -> None:
        with self.assertRaises(ValueError):
            create_event(
                self.session,
                assessment_id=self.assessment.id,
                event_type=InvestigationEventType.MESSAGE,
                actor_type=InvestigationActorType.AGENT,
                actor_name="climate_agent",
                message="   ",
            )

    def test_create_event_rejects_blank_actor_name(self) -> None:
        with self.assertRaises(ValueError):
            create_event(
                self.session,
                assessment_id=self.assessment.id,
                event_type=InvestigationEventType.MESSAGE,
                actor_type=InvestigationActorType.AGENT,
                actor_name="   ",
                message="Evidence retrieved.",
            )

    def test_create_event_rejects_unknown_investigation(self) -> None:
        with self.assertRaises(InvestigationNotFoundError):
            create_event(
                self.session,
                assessment_id=uuid4(),
                event_type=InvestigationEventType.MESSAGE,
                actor_type=InvestigationActorType.AGENT,
                actor_name="climate_agent",
                message="Evidence retrieved.",
            )

    def test_get_events_rejects_unknown_investigation(self) -> None:
        with self.assertRaises(InvestigationNotFoundError):
            get_events(self.session, uuid4())

    def test_get_events_after_returns_only_later_events(self) -> None:
        first = create_event(
            self.session,
            assessment_id=self.assessment.id,
            event_type=InvestigationEventType.MESSAGE,
            actor_type=InvestigationActorType.HUMAN,
            actor_name="user",
            message="First message",
        )
        second = create_event(
            self.session,
            assessment_id=self.assessment.id,
            event_type=InvestigationEventType.MESSAGE,
            actor_type=InvestigationActorType.ORCHESTRATOR,
            actor_name="orchestrator",
            message="Second message",
        )

        second.created_at = first.created_at
        self.session.commit()

        ordered = get_events(self.session, self.assessment.id)
        cursor = ordered[0]
        expected = [event.id for event in ordered[1:]]

        actual = get_events_after(
            self.session,
            self.assessment.id,
            cursor.id,
        )

        self.assertEqual(len(ordered), 2)
        self.assertEqual([event.id for event in actual], expected)
        self.assertEqual(len(actual), 1)

    def test_get_events_after_rejects_cursor_from_another_investigation(
        self,
    ) -> None:
        other_assessment = models.Assessment(
            name="Another investigation",
            description="Another question",
            status="draft",
            input_json={},
        )
        self.session.add(other_assessment)
        self.session.flush()

        foreign_event = create_event(
            self.session,
            assessment_id=other_assessment.id,
            event_type=InvestigationEventType.MESSAGE,
            actor_type=InvestigationActorType.HUMAN,
            actor_name="user",
            message="Unrelated message",
        )
        self.session.commit()

        with self.assertRaises(ValueError):
            get_events_after(
                self.session,
                self.assessment.id,
                foreign_event.id,
            )

    def test_get_events_after_rejects_unknown_investigation(self) -> None:
        with self.assertRaises(InvestigationNotFoundError):
            get_events_after(self.session, uuid4())


if __name__ == "__main__":
    unittest.main()
