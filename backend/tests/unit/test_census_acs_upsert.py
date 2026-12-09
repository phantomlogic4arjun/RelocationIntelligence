import unittest
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from relocation_intelligence.data_sources.census.acs_importer import (
    upsert_observations,
)


class TestACSObservationUpsert(unittest.TestCase):
    def setUp(self):
        self.session = Mock()
        self.dataset = SimpleNamespace(id=uuid4())

    def make_row(self, index):
        return {
            "id": uuid4(),
            "geography_id": uuid4(),
            "indicator_code": f"TEST_{index}",
            "value": Decimal("100"),
            "unit": "persons",
            "period_start": date(2020, 1, 1),
            "period_end": date(2024, 12, 31),
            "margin_of_error": Decimal("5"),
            "suppression_status": None,
            "metadata_json": {"test": True},
        }

    def test_builds_postgresql_upsert_statement(self):
        rows = [self.make_row(1)]

        total = upsert_observations(
            self.session,
            self.dataset,
            rows,
        )

        self.assertEqual(total, 1)
        self.session.execute.assert_called_once()

        statement = self.session.execute.call_args.args[0]
        sql = str(statement.compile(dialect=postgresql.dialect()))

        self.assertIn("ON CONFLICT", sql)
        self.assertIn("dataset_id", sql)
        self.assertIn("geography_id", sql)
        self.assertIn("indicator_code", sql)
        self.assertIn("period_start", sql)
        self.assertIn("period_end", sql)
        self.assertIn("DO UPDATE SET", sql)
        self.assertIn("updated_at = now()", sql)

    def test_batches_observations_in_groups_of_one_thousand(self):
        rows = [self.make_row(index) for index in range(1001)]

        total = upsert_observations(
            self.session,
            self.dataset,
            rows,
        )

        self.assertEqual(total, 1001)
        self.assertEqual(self.session.execute.call_count, 2)

    def test_empty_observation_list_does_not_execute(self):
        total = upsert_observations(
            self.session,
            self.dataset,
            [],
        )

        self.assertEqual(total, 0)
        self.session.execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()
