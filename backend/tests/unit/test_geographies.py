import unittest
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from relocation_intelligence.infrastructure.database import models  # noqa: F401
from relocation_intelligence.infrastructure.database.base import Base
from relocation_intelligence.infrastructure.database.dependencies import get_db
from relocation_intelligence.main import app


class GeographyEndpointTests(unittest.TestCase):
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

    def test_create_and_retrieve_state(self) -> None:
        country_response = self.client.post(
            "/geographies",
            json={
                "name": "United States",
                "geography_type": "country",
                "geoid": "US",
            },
        )
        self.assertEqual(country_response.status_code, 201)
        country_id = country_response.json()["id"]

        state_response = self.client.post(
            "/geographies",
            json={
                "name": "Pennsylvania",
                "geography_type": "state",
                "geoid": "42",
                "parent_id": country_id,
                "state_fips": "42",
            },
        )
        self.assertEqual(state_response.status_code, 201)
        state_id = state_response.json()["id"]

        retrieve_response = self.client.get(f"/geographies/{state_id}")
        self.assertEqual(retrieve_response.status_code, 200)
        self.assertEqual(retrieve_response.json()["geoid"], "42")

    def test_duplicate_geoid_returns_conflict(self) -> None:
        payload = {
            "name": "Pennsylvania",
            "geography_type": "state",
            "geoid": "42",
        }
        self.assertEqual(
            self.client.post("/geographies", json=payload).status_code,
            201,
        )
        self.assertEqual(
            self.client.post("/geographies", json=payload).status_code,
            409,
        )

    def test_invalid_parent_type_is_rejected(self) -> None:
        country_response = self.client.post(
            "/geographies",
            json={
                "name": "United States",
                "geography_type": "country",
                "geoid": "US",
            },
        )
        country_id = country_response.json()["id"]

        response = self.client.post(
            "/geographies",
            json={
                "name": "Philadelphia County",
                "geography_type": "county",
                "geoid": "42101",
                "parent_id": country_id,
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_unknown_geography_returns_not_found(self) -> None:
        response = self.client.get(f"/geographies/{uuid4()}")
        self.assertEqual(response.status_code, 404)

    def test_list_geographies(self) -> None:
        self.client.post(
            "/geographies",
            json={
                "name": "Pennsylvania",
                "geography_type": "state",
                "geoid": "42",
            },
        )
        response = self.client.get(
            "/geographies",
            params={"geography_type": "state"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)


if __name__ == "__main__":
    unittest.main()
