import os
import unittest
from datetime import date
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import create_engine, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from relocation_intelligence.data_sources.census.acs_importer import (
    upsert_observations,
)
from relocation_intelligence.infrastructure.database.models import (
    Dataset,
    DataSource,
    Geography,
    IndicatorObservation,
)

TEST_DATABASE_NAME = "relocation_intelligence_test"


class TestACSPostgresUpsert(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        database_url = os.environ.get("RELOCATION_TEST_DATABASE_URL")

        if not database_url:
            raise unittest.SkipTest("RELOCATION_TEST_DATABASE_URL is not configured")

        url = make_url(database_url)

        if url.get_backend_name() != "postgresql":
            raise RuntimeError("ACS integration tests require PostgreSQL")

        if url.database != TEST_DATABASE_NAME:
            raise RuntimeError(
                f"Refusing to run ACS integration tests: expected database {TEST_DATABASE_NAME!r}"
            )

        if url.database == "relocation_intelligence":
            raise RuntimeError("Refusing to run integration tests against the development database")

        cls.engine = create_engine(
            database_url,
            pool_pre_ping=True,
        )

        actual_database = None

        try:
            with cls.engine.connect() as connection:
                actual_database = connection.scalar(select(func.current_database()))
                actual_role = connection.scalar(select(func.current_user()))

        except Exception:
            cls.engine.dispose()
            raise

        if actual_database != TEST_DATABASE_NAME:
            cls.engine.dispose()
            raise RuntimeError("Connected database does not match the required test database")
        if actual_role != "relocation_test":
            cls.engine.dispose()
            raise RuntimeError("Refusing to run integration tests with an unexpected role")

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "engine"):
            cls.engine.dispose()

    def setUp(self):
        self.connection = self.engine.connect()
        self.transaction = self.connection.begin()

        self.session = Session(
            bind=self.connection,
            join_transaction_mode="create_savepoint",
            autoflush=False,
            expire_on_commit=False,
        )

        source = DataSource(
            code=f"acs_integration_{uuid4().hex}",
            name="ACS Integration Test Source",
            publisher="U.S. Census Bureau",
            base_url="https://api.census.gov/",
            description="Temporary integration-test source",
            is_active=True,
        )
        self.session.add(source)
        self.session.flush()

        self.dataset = Dataset(
            data_source_id=source.id,
            dataset_code=f"acs_integration_{uuid4().hex}",
            name="ACS Integration Test Dataset",
            vintage="2024",
            geography_type="county",
            period_start=date(2020, 1, 1),
            period_end=date(2024, 12, 31),
            source_url="https://api.census.gov/data/2024/acs/acs5",
            coverage_notes="Temporary integration-test dataset",
            metadata_json={"test": True},
        )
        self.session.add(self.dataset)

        self.geography = Geography(
            name="ACS Integration Test County",
            geography_type="county",
            geoid=f"TEST{uuid4().hex[:8]}",
            vintage="2024",
            metadata_json={"test": True},
        )
        self.session.add(self.geography)
        self.session.flush()

    def tearDown(self):
        self.session.close()
        self.transaction.rollback()
        self.connection.close()

    def make_observation(self, value):
        return {
            "id": uuid4(),
            "geography_id": self.geography.id,
            "indicator_code": "ACS_INTEGRATION_TEST",
            "value": Decimal(value),
            "unit": "persons",
            "period_start": date(2020, 1, 1),
            "period_end": date(2024, 12, 31),
            "margin_of_error": Decimal("5"),
            "suppression_status": None,
            "metadata_json": {"test": True},
        }

    def test_repeated_upsert_updates_existing_observation(self):
        first_observation = self.make_observation("100")
        second_observation = self.make_observation("125")

        first_count = upsert_observations(
            self.session,
            self.dataset,
            [first_observation],
        )
        self.session.flush()

        self.assertEqual(first_count, 1)

        first_row = self.session.scalar(
            select(IndicatorObservation).where(
                IndicatorObservation.dataset_id == self.dataset.id,
                IndicatorObservation.geography_id == self.geography.id,
                IndicatorObservation.indicator_code == "ACS_INTEGRATION_TEST",
            )
        )

        self.assertIsNotNone(first_row)
        original_id = first_row.id
        self.assertEqual(first_row.value, Decimal("100"))

        second_count = upsert_observations(
            self.session,
            self.dataset,
            [second_observation],
        )
        self.session.flush()
        self.session.expire_all()
        self.assertEqual(second_count, 1)

        observations = self.session.scalars(
            select(IndicatorObservation).where(
                IndicatorObservation.dataset_id == self.dataset.id,
                IndicatorObservation.geography_id == self.geography.id,
                IndicatorObservation.indicator_code == "ACS_INTEGRATION_TEST",
            )
        ).all()

        self.assertEqual(len(observations), 1)
        self.assertEqual(observations[0].id, original_id)
        self.assertEqual(observations[0].value, Decimal("125"))
        self.assertEqual(
            observations[0].margin_of_error,
            Decimal("5"),
        )


if __name__ == "__main__":
    unittest.main()
