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


class GeographyRelationshipEndpointTests(unittest.TestCase):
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

    def create_geography(
        self,
        name: str,
        geography_type: str,
        geoid: str,
    ) -> str:
        response = self.client.post(
            "/geographies",
            json={
                "name": name,
                "geography_type": geography_type,
                "geoid": geoid,
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def create_metro_with_two_counties(self) -> tuple[str, str, str]:
        metro_id = self.create_geography(
            "Philadelphia-Camden-Wilmington",
            "metropolitan_statistical_area",
            "37980",
        )

        county_pa_id = self.create_geography(
            "Philadelphia County",
            "county",
            "42101",
        )

        county_nj_id = self.create_geography(
            "Camden County",
            "county",
            "34007",
        )

        return metro_id, county_pa_id, county_nj_id

    def test_create_metro_relationships_across_states(self) -> None:
        metro_id, county_pa_id, county_nj_id = self.create_metro_with_two_counties()

        for county_id in (county_pa_id, county_nj_id):
            response = self.client.post(
                "/geography-relationships",
                json={
                    "source_geography_id": metro_id,
                    "target_geography_id": county_id,
                    "relationship_type": "contains",
                },
            )
            self.assertEqual(response.status_code, 201, response.text)

        response = self.client.get(
            "/geography-relationships",
            params={"source_geography_id": metro_id},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 2)

    def test_duplicate_relationship_returns_conflict(self) -> None:
        metro_id, county_pa_id, _ = self.create_metro_with_two_counties()

        payload = {
            "source_geography_id": metro_id,
            "target_geography_id": county_pa_id,
            "relationship_type": "contains",
        }

        self.assertEqual(
            self.client.post(
                "/geography-relationships",
                json=payload,
            ).status_code,
            201,
        )

        response = self.client.post(
            "/geography-relationships",
            json=payload,
        )

        self.assertEqual(response.status_code, 409)

    def test_invalid_contains_relationship_returns_422(self) -> None:
        state_id = self.create_geography(
            "Pennsylvania",
            "state",
            "42",
        )
        county_id = self.create_geography(
            "Philadelphia County",
            "county",
            "42101",
        )

        response = self.client.post(
            "/geography-relationships",
            json={
                "source_geography_id": state_id,
                "target_geography_id": county_id,
                "relationship_type": "contains",
            },
        )

        self.assertEqual(response.status_code, 422)

    def test_missing_geography_returns_404(self) -> None:
        county_id = self.create_geography(
            "Philadelphia County",
            "county",
            "42101",
        )

        response = self.client.post(
            "/geography-relationships",
            json={
                "source_geography_id": str(uuid4()),
                "target_geography_id": county_id,
                "relationship_type": "contains",
            },
        )

        self.assertEqual(response.status_code, 404)

    def test_self_relationship_returns_422(self) -> None:
        metro_id = self.create_geography(
            "Philadelphia-Camden-Wilmington",
            "metropolitan_statistical_area",
            "37980",
        )

        response = self.client.post(
            "/geography-relationships",
            json={
                "source_geography_id": metro_id,
                "target_geography_id": metro_id,
                "relationship_type": "contains",
            },
        )

        self.assertEqual(response.status_code, 422)

    def test_invalid_uuid_filter_returns_422(self) -> None:
        response = self.client.get(
            "/geography-relationships",
            params={"source_geography_id": "not-a-uuid"},
        )

        self.assertEqual(response.status_code, 422)

    def test_filter_by_relationship_type(self) -> None:
        metro_id, county_pa_id, county_nj_id = self.create_metro_with_two_counties()

        for county_id in (county_pa_id, county_nj_id):
            self.client.post(
                "/geography-relationships",
                json={
                    "source_geography_id": metro_id,
                    "target_geography_id": county_id,
                    "relationship_type": "contains",
                },
            )

        response = self.client.get(
            "/geography-relationships",
            params={"relationship_type": "contains"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 2)


if __name__ == "__main__":
    unittest.main()
