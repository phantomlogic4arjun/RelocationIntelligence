import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from relocation_intelligence.data_sources.census.acs import (
    VARIABLES,
    ACSRecord,
    ParsedValue,
)
from relocation_intelligence.data_sources.census.acs_importer import (
    ACSImportError,
    build_derived_values,
    build_observation_rows,
    resolve_geography,
    upsert_observations,
)


class TestACSGeographyResolution(unittest.TestCase):
    def setUp(self):
        self.place = SimpleNamespace(
            id=uuid4(),
            geography_type="place",
            geoid="4260000",
            vintage="2024",
        )
        self.cdp = SimpleNamespace(
            id=uuid4(),
            geography_type="census_designated_place",
            geoid="4260001",
            vintage="2024",
        )
        self.metro = SimpleNamespace(
            id=uuid4(),
            geography_type="metropolitan_statistical_area",
            geoid="37980",
            vintage="2023",
        )
        self.micro = SimpleNamespace(
            id=uuid4(),
            geography_type="micropolitan_statistical_area",
            geoid="12345",
            vintage="2023",
        )

    def test_resolves_incorporated_place(self):
        record = ACSRecord("place", "4260000", "Philadelphia city", {})
        result = resolve_geography(
            record,
            {("place", "4260000", "2024"): self.place},
        )
        self.assertIs(result, self.place)

    def test_resolves_census_designated_place(self):
        record = ACSRecord("place", "4260001", "Example CDP", {})
        result = resolve_geography(
            record,
            {("census_designated_place", "4260001", "2024"): self.cdp},
        )
        self.assertIs(result, self.cdp)

    def test_resolves_metropolitan_area(self):
        record = ACSRecord(
            "metropolitan_statistical_area",
            "37980",
            "Philadelphia-Camden-Wilmington, PA-NJ-DE-MD",
            {},
        )
        result = resolve_geography(
            record,
            {("metropolitan_statistical_area", "37980", "2023"): self.metro},
        )
        self.assertIs(result, self.metro)

    def test_resolves_micropolitan_area(self):
        record = ACSRecord(
            "metropolitan_statistical_area",
            "12345",
            "Example Micropolitan Area",
            {},
        )
        result = resolve_geography(
            record,
            {("micropolitan_statistical_area", "12345", "2023"): self.micro},
        )
        self.assertIs(result, self.micro)

    def test_returns_none_for_unmatched_geography(self):
        record = ACSRecord("county", "42101", "Philadelphia County", {})
        self.assertIsNone(resolve_geography(record, {}))

    def test_does_not_resolve_wrong_vintage(self):
        record = ACSRecord("county", "42101", "Philadelphia County", {})
        wrong_vintage = SimpleNamespace(
            id=uuid4(),
            geography_type="county",
            geoid="42101",
            vintage="2026",
        )
        result = resolve_geography(
            record,
            {("county", "42101", "2026"): wrong_vintage},
        )
        self.assertIsNone(result)

    def test_rejects_unsupported_geography_type(self):
        record = ACSRecord("unsupported", "123", "Unknown", {})
        with self.assertRaises(ACSImportError):
            resolve_geography(record, {})


class TestACSObservationPreparation(unittest.TestCase):
    def make_record(self, overrides=None):
        values = {}

        for variable in VARIABLES:
            values[variable] = ParsedValue(Decimal("100"), None)
            values[f"{variable}_MOE"] = ParsedValue(Decimal("5"), None)

        values.update(
            {
                "B01003_001": ParsedValue(Decimal("1579706"), None),
                "B01003_001_MOE": ParsedValue(
                    None,
                    "controlled_estimate_moe_unavailable",
                ),
                "B15003_001": ParsedValue(Decimal("1000"), None),
                "B15003_022": ParsedValue(Decimal("200"), None),
                "B15003_023": ParsedValue(Decimal("100"), None),
                "B15003_024": ParsedValue(Decimal("50"), None),
                "B15003_025": ParsedValue(Decimal("25"), None),
                "B17001_001": ParsedValue(Decimal("900"), None),
                "B17001_002": ParsedValue(Decimal("180"), None),
            }
        )

        values.update(overrides or {})

        return ACSRecord(
            geography_type="county",
            geoid="42101",
            name="Philadelphia County, Pennsylvania",
            values=values,
        )

    def setUp(self):
        self.geography = SimpleNamespace(
            id=uuid4(),
            geography_type="county",
            geoid="42101",
            vintage="2024",
        )
        self.geographies = {
            ("county", "42101", "2024"): self.geography,
        }

    def test_builds_raw_observations_with_moe(self):
        record = self.make_record()
        rows, matched, missing = build_observation_rows(
            [record],
            self.geographies,
        )

        population = next(row for row in rows if row["indicator_code"] == "B01003_001")

        self.assertEqual(population["value"], Decimal("1579706"))
        self.assertIsNone(population["margin_of_error"])
        self.assertIsNone(population["suppression_status"])
        self.assertEqual(
            population["metadata_json"]["moe_special_status"],
            "controlled_estimate_moe_unavailable",
        )
        self.assertEqual(population["geography_id"], self.geography.id)
        self.assertEqual(matched["county"], 1)
        self.assertEqual(sum(missing.values()), 0)

    def test_builds_education_and_poverty_percentages(self):
        derived = build_derived_values(self.make_record())
        results = {item["indicator_code"]: item for item in derived}

        self.assertEqual(
            results["B15003_BA_PLUS_PCT"]["value"],
            Decimal("37.5"),
        )
        self.assertEqual(
            results["B17001_BELOW_POVERTY_PCT"]["value"],
            Decimal("20"),
        )
        self.assertIs(
            results["B15003_BA_PLUS_PCT"]["metadata_json"]["margin_of_error_calculated"],
            False,
        )

    def test_does_not_calculate_education_percentage_with_missing_component(self):
        record = self.make_record(
            {
                "B15003_024": ParsedValue(None, "estimate_unavailable"),
            }
        )

        derived = build_derived_values(record)
        codes = {item["indicator_code"] for item in derived}

        self.assertNotIn("B15003_BA_PLUS_PCT", codes)
        self.assertIn("B17001_BELOW_POVERTY_PCT", codes)

    def test_does_not_calculate_poverty_percentage_with_missing_numerator(self):
        record = self.make_record(
            {
                "B17001_002": ParsedValue(None, "estimate_unavailable"),
            }
        )

        derived = build_derived_values(record)
        codes = {item["indicator_code"] for item in derived}

        self.assertNotIn("B17001_BELOW_POVERTY_PCT", codes)
        self.assertIn("B15003_BA_PLUS_PCT", codes)

    def test_does_not_calculate_poverty_percentage_with_missing_denominator(self):
        record = self.make_record(
            {
                "B17001_001": ParsedValue(
                    None,
                    "insufficient_sample_cases",
                ),
            }
        )

        derived = build_derived_values(record)
        codes = {item["indicator_code"] for item in derived}

        self.assertNotIn("B17001_BELOW_POVERTY_PCT", codes)

    def test_does_not_calculate_percentage_with_zero_denominator(self):
        record = self.make_record(
            {
                "B15003_001": ParsedValue(Decimal("0"), None),
                "B17001_001": ParsedValue(Decimal("0"), None),
            }
        )

        self.assertEqual(build_derived_values(record), [])

    def test_rejects_education_percentage_above_100(self):
        record = self.make_record(
            {
                "B15003_001": ParsedValue(Decimal("1000"), None),
                "B15003_022": ParsedValue(Decimal("500"), None),
                "B15003_023": ParsedValue(Decimal("300"), None),
                "B15003_024": ParsedValue(Decimal("200"), None),
                "B15003_025": ParsedValue(Decimal("1"), None),
            }
        )

        with self.assertRaises(ACSImportError):
            build_derived_values(record)

    def test_rejects_poverty_percentage_above_100(self):
        record = self.make_record(
            {
                "B17001_001": ParsedValue(Decimal("900"), None),
                "B17001_002": ParsedValue(Decimal("901"), None),
            }
        )

        with self.assertRaises(ACSImportError):
            build_derived_values(record)

    def test_preserves_special_estimate_and_moe_statuses(self):
        record = self.make_record(
            {
                "B19013_001": ParsedValue(
                    None,
                    "median_open_ended_interval",
                ),
                "B19013_001_MOE": ParsedValue(
                    None,
                    "moe_unavailable",
                ),
            }
        )

        rows, _, _ = build_observation_rows(
            [record],
            self.geographies,
        )

        income = next(row for row in rows if row["indicator_code"] == "B19013_001")

        self.assertIsNone(income["value"])
        self.assertIsNone(income["margin_of_error"])
        self.assertEqual(
            income["suppression_status"],
            "median_open_ended_interval",
        )
        self.assertEqual(
            income["metadata_json"]["moe_special_status"],
            "moe_unavailable",
        )

    def test_unmatched_geography_is_reported_and_skipped(self):
        record = self.make_record()
        rows, matched, missing = build_observation_rows([record], {})

        self.assertEqual(rows, [])
        self.assertEqual(matched["county"], 0)
        self.assertEqual(missing["county"], 1)

    def test_rejects_duplicate_acs_records(self):
        record = self.make_record()

        with self.assertRaises(ACSImportError):
            build_observation_rows(
                [record, record],
                self.geographies,
            )

    def test_adds_derived_observations_without_moe(self):
        record = self.make_record()
        rows, _, _ = build_observation_rows(
            [record],
            self.geographies,
        )

        derived = next(row for row in rows if row["indicator_code"] == "B15003_BA_PLUS_PCT")

        self.assertIsNone(derived["margin_of_error"])
        self.assertIsNone(derived["suppression_status"])
        self.assertTrue(derived["metadata_json"]["derived"])


class TestACSObservationUpsert(unittest.TestCase):
    def setUp(self):
        self.session = MagicMock()
        self.dataset = SimpleNamespace(id=uuid4())

    def make_observation(self, index):
        return {
            "id": uuid4(),
            "geography_id": uuid4(),
            "indicator_code": f"TEST_{index}",
            "value": Decimal(index),
            "unit": "persons",
            "period_start": None,
            "period_end": None,
            "margin_of_error": None,
            "suppression_status": None,
            "metadata_json": {},
        }

    def test_returns_zero_without_executing_for_empty_rows(self):
        result = upsert_observations(
            self.session,
            self.dataset,
            [],
        )

        self.assertEqual(result, 0)
        self.session.execute.assert_not_called()

    def test_executes_postgresql_upsert_with_expected_conflict_key(self):
        rows = [self.make_observation(1)]

        result = upsert_observations(
            self.session,
            self.dataset,
            rows,
        )

        self.assertEqual(result, 1)
        self.session.execute.assert_called_once()

        statement = self.session.execute.call_args.args[0]
        compiled = str(statement.compile(dialect=postgresql.dialect()))

        self.assertIn("ON CONFLICT", compiled)
        self.assertIn(
            "(dataset_id, geography_id, indicator_code, period_start, period_end)",
            compiled,
        )
        self.assertIn("DO UPDATE SET", compiled)
        self.assertIn("updated_at", compiled)

    def test_does_not_update_existing_observation_id_on_conflict(self):
        rows = [self.make_observation(1)]

        upsert_observations(
            self.session,
            self.dataset,
            rows,
        )

        statement = self.session.execute.call_args.args[0]
        compiled = str(statement.compile(dialect=postgresql.dialect()))

        update_clause = compiled.split("DO UPDATE SET", maxsplit=1)[1]

        self.assertNotIn("id =", update_clause)
        self.assertIn("value =", update_clause)
        self.assertIn("metadata_json =", update_clause)

    def test_batches_observations_in_groups_of_one_thousand(self):
        rows = [self.make_observation(index) for index in range(2001)]

        result = upsert_observations(
            self.session,
            self.dataset,
            rows,
        )

        self.assertEqual(result, 2001)
        self.assertEqual(self.session.execute.call_count, 3)

        batch_sizes = [
            len(call.args[0].compile(dialect=postgresql.dialect()).params)
            for call in self.session.execute.call_args_list
        ]

        self.assertEqual(batch_sizes, [11000, 11000, 11])


if __name__ == "__main__":
    unittest.main()
