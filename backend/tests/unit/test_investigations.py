import unittest
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from relocation_intelligence.infrastructure.database import models
from relocation_intelligence.infrastructure.database.base import Base
from relocation_intelligence.infrastructure.database.dependencies import get_db
from relocation_intelligence.main import app


class InvestigationEndpointTests(unittest.TestCase):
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

        def override_get_db():
            session = self.session_factory()
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def test_create_investigation_persists_human_message(self) -> None:
        question = "Help me compare places to live in Pennsylvania."

        response = self.client.post(
            "/investigations",
            json={
                "question": question,
                "context": {"state": "PA"},
            },
        )

        self.assertEqual(response.status_code, 201)
        body = response.json()

        self.assertEqual(body["description"], question)
        self.assertEqual(body["status"], "draft")
        self.assertEqual(body["input_json"], {"state": "PA"})
        self.assertEqual(len(body["events"]), 1)

        event = body["events"][0]
        self.assertEqual(event["event_type"], "message")
        self.assertEqual(event["actor_type"], "human")
        self.assertEqual(event["actor_name"], "user")
        self.assertEqual(event["message"], question)

        with self.session_factory() as session:
            investigation = session.get(
                models.Assessment,
                UUID(body["id"]),
            )
            events = session.scalars(
                select(models.InvestigationEvent).where(
                    models.InvestigationEvent.assessment_id == UUID(body["id"])
                )
            ).all()

        self.assertIsNotNone(investigation)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].message, question)

    def test_list_investigations(self) -> None:
        self.client.post(
            "/investigations",
            json={"question": "Compare housing costs."},
        )
        self.client.post(
            "/investigations",
            json={"question": "Compare climate."},
        )

        response = self.client.get("/investigations")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 2)
        self.assertEqual(len(response.json()["items"]), 2)

    def test_retrieve_investigation_with_event_history(self) -> None:
        create_response = self.client.post(
            "/investigations",
            json={"question": "Find a suitable place to relocate."},
        )
        investigation_id = create_response.json()["id"]

        response = self.client.get(f"/investigations/{investigation_id}")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["id"], investigation_id)
        self.assertEqual(len(response.json()["events"]), 1)
        self.assertEqual(
            response.json()["events"][0]["actor_type"],
            "human",
        )

    def test_unknown_investigation_returns_not_found(self) -> None:
        response = self.client.get(f"/investigations/{uuid4()}")

        self.assertEqual(response.status_code, 404)

    def test_blank_question_is_rejected(self) -> None:
        response = self.client.post(
            "/investigations",
            json={"question": "   "},
        )

        self.assertEqual(response.status_code, 422)

    def test_follow_up_message_updates_geography_context(self) -> None:
        created = self.client.post(
            "/investigations",
            json={"question": "Compare places to live."},
        )
        investigation_id = created.json()["id"]
        geography_id = str(uuid4())

        response = self.client.post(
            f"/investigations/{investigation_id}/messages",
            json={
                "message": "Include these locations in the comparison.",
                "context": {"geography_ids": [geography_id]},
            },
        )

        self.assertEqual(response.status_code, 201)

        detail = self.client.get(f"/investigations/{investigation_id}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(
            detail.json()["input_json"]["geography_ids"],
            [geography_id],
        )


if __name__ == "__main__":
    unittest.main()
