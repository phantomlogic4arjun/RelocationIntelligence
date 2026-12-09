import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from relocation_intelligence.data_sources.bls.laus import (
    LAUSArea,
    LAUSCatalog,
    LAUSFootnote,
    LAUSPeriod,
    LAUSSeries,
)
from relocation_intelligence.data_sources.bls.laus_importer import (
    LAUSImportError,
    LAUSObservation,
    build_observation_rows,
    discover_state_data_files,
    read_laus_observations,
    resolve_laus_geography,
    upsert_observations,
)


class TestLAUSImporter(unittest.TestCase):
    def setUp(self):
        self.area = LAUSArea(
            area_type_code="F",
            area_code="CN4209100000000",
            area_text="Montgomery County, PA",
            display_level=1,
            selectable="T",
            sort_sequence=1,
        )
        self.series = LAUSSeries(
            series_id="LAUCN420910000000003",
            area_type_code="F",
            area_code=self.area.area_code,
            measure_code="03",
            seasonal="U",
            srd_code="00",
            series_title="Unemployment Rate",
            footnote_codes=("P",),
            begin_year=1990,
            begin_period="M01",
            end_year=2026,
            end_period="M09",
        )
        self.catalog = LAUSCatalog(
            areas={self.area.area_code: self.area},
            area_types={},
            series={self.series.series_id: self.series},
            measures={},
            periods={
                "M01": LAUSPeriod("M01", "JAN", "January"),
                "M09": LAUSPeriod("M09", "SEP", "September"),
                "M13": LAUSPeriod("M13", "AN AV", "Annual Average"),
            },
            footnotes={
                "P": LAUSFootnote("P", "Preliminary"),
                "G": LAUSFootnote("G", "Annual estimates are 11-month averages."),
            },
        )
        self.geography = SimpleNamespace(
            id=uuid4(),
            geography_type="county",
            geoid="42091",
            vintage="2026",
        )
        self.geographies = {
            ("county", "42091", "2026"): self.geography,
        }

    def make_observation(
        self,
        *,
        year=2026,
        period="M09",
        value=Decimal("4.2"),
        footnotes=("P",),
    ):
        return LAUSObservation(
            series_id=self.series.series_id,
            year=year,
            period=period,
            value=value,
            footnote_codes=footnotes,
            source_file="la.data.45.Pennsylvania",
            source_line=2,
        )

    def test_resolves_county_geography_using_2026_vintage(self):
        result = resolve_laus_geography(self.area, self.geographies)
        self.assertIs(result, self.geography)

    def test_resolves_state_metro_and_micro_area_codes(self):
        examples = (
            ("A", "ST4200000000000", "state", "42", "2026"),
            ("B", "MT4237980000000", "metropolitan_statistical_area", "37980", "2023"),
            ("D", "MC4237980000000", "micropolitan_statistical_area", "37980", "2023"),
        )

        for area_type, area_code, geography_type, geoid, vintage in examples:
            with self.subTest(area_code=area_code):
                area = LAUSArea(
                    area_type_code=area_type,
                    area_code=area_code,
                    area_text="Test area",
                    display_level=1,
                    selectable="T",
                    sort_sequence=1,
                )
                geography = SimpleNamespace(
                    id=uuid4(),
                    geography_type=geography_type,
                    geoid=geoid,
                    vintage=vintage,
                )
                index = {(geography_type, geoid, vintage): geography}
                self.assertIs(resolve_laus_geography(area, index), geography)

    def test_rejects_malformed_area_code(self):
        malformed = LAUSArea(
            area_type_code="F",
            area_code="CN420910000000",
            area_text="Malformed",
            display_level=1,
            selectable="T",
            sort_sequence=1,
        )
        with self.assertRaisesRegex(LAUSImportError, "length"):
            resolve_laus_geography(malformed, {})

    def test_builds_monthly_observation(self):
        rows, stats = build_observation_rows(
            [self.make_observation()],
            self.catalog,
            self.geographies,
        )

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["period_start"], date(2026, 9, 1))
        self.assertEqual(rows[0]["period_end"], date(2026, 9, 30))
        self.assertEqual(rows[0]["indicator_code"], "LAUS_03_U")
        self.assertEqual(rows[0]["unit"], "percent")
        self.assertEqual(rows[0]["value"], Decimal("4.2"))
        self.assertEqual(rows[0]["metadata_json"]["period_type"], "monthly")
        self.assertEqual(stats["matched_observations"], 1)

    def test_builds_annual_average_without_treating_it_as_december(self):
        rows, _ = build_observation_rows(
            [
                self.make_observation(
                    year=2025,
                    period="M13",
                    value=Decimal("4.5"),
                    footnotes=("G",),
                )
            ],
            self.catalog,
            self.geographies,
        )

        self.assertEqual(rows[0]["period_start"], date(2025, 1, 1))
        self.assertEqual(rows[0]["period_end"], date(2025, 12, 31))
        self.assertEqual(
            rows[0]["metadata_json"]["period_type"],
            "annual_average",
        )
        self.assertEqual(
            rows[0]["metadata_json"]["footnotes"][0]["code"],
            "G",
        )

    def test_preserves_unavailable_value_as_null(self):
        rows, _ = build_observation_rows(
            [self.make_observation(value=None, footnotes=())],
            self.catalog,
            self.geographies,
        )

        self.assertIsNone(rows[0]["value"])
        self.assertEqual(rows[0]["suppression_status"], "not_available")

    def test_preserves_seasonal_adjustment_in_indicator_code(self):
        adjusted_series = LAUSSeries(
            **{
                **self.series.__dict__,
                "seasonal": "S",
            }
        )
        catalog = LAUSCatalog(
            **{
                **self.catalog.__dict__,
                "series": {adjusted_series.series_id: adjusted_series},
            }
        )

        rows, _ = build_observation_rows(
            [self.make_observation()],
            catalog,
            self.geographies,
        )

        self.assertEqual(rows[0]["indicator_code"], "LAUS_03_S")
        self.assertEqual(
            rows[0]["metadata_json"]["seasonal_adjustment"],
            "seasonally_adjusted",
        )

    def test_identical_duplicate_observations_are_counted_once(self):
        observation = self.make_observation()
        rows, stats = build_observation_rows(
            [observation, observation],
            self.catalog,
            self.geographies,
        )

        self.assertEqual(len(rows), 1)
        self.assertEqual(stats["identical_duplicates"], 1)

    def test_conflicting_duplicate_observations_are_rejected(self):
        first = self.make_observation(value=Decimal("4.2"))
        second = self.make_observation(value=Decimal("4.3"))

        with self.assertRaisesRegex(LAUSImportError, "Conflicting duplicate"):
            build_observation_rows(
                [first, second],
                self.catalog,
                self.geographies,
            )

    def test_unmatched_geography_is_reported_and_skipped(self):
        rows, stats = build_observation_rows(
            [self.make_observation()],
            self.catalog,
            {},
        )

        self.assertEqual(rows, [])
        self.assertEqual(stats["unmatched_geography"], 1)

    def test_reads_bls_observation_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "la.data.45.Pennsylvania"
            path.write_text(
                "series_id\tyear\tperiod\tvalue\tfootnote_codes\n"
                f"{self.series.series_id}\t2026\tM09\t4.2\tP\n",
                encoding="utf-8",
            )

            observations = list(read_laus_observations(path))

        self.assertEqual(len(observations), 1)
        self.assertEqual(observations[0].value, Decimal("4.2"))
        self.assertEqual(observations[0].footnote_codes, ("P",))

    def test_reads_unavailable_value_as_none(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "la.data.45.Pennsylvania"
            path.write_text(
                "series_id\tyear\tperiod\tvalue\tfootnote_codes\n"
                f"{self.series.series_id}\t2026\tM09\t-\tN\n",
                encoding="utf-8",
            )

            observations = list(read_laus_observations(path))

        self.assertIsNone(observations[0].value)
        self.assertEqual(observations[0].footnote_codes, ("N",))

    def test_discovers_state_files_but_excludes_national_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            state_file = root / "la.data.45.Pennsylvania"
            national_file = root / "la.data.60.Metro"
            state_file.touch()
            national_file.touch()

            files = discover_state_data_files(root)

        self.assertEqual(files, [state_file])

    def test_builds_postgresql_upsert_statement(self):
        session = Mock()
        dataset = SimpleNamespace(id=uuid4())
        row = {
            "id": uuid4(),
            "geography_id": uuid4(),
            "indicator_code": "LAUS_03_U",
            "value": Decimal("4.2"),
            "unit": "percent",
            "period_start": date(2026, 9, 1),
            "period_end": date(2026, 9, 30),
            "margin_of_error": None,
            "suppression_status": None,
            "metadata_json": {"test": True},
        }

        total = upsert_observations(session, dataset, [row])

        self.assertEqual(total, 1)
        statement = session.execute.call_args.args[0]
        sql = str(statement.compile(dialect=postgresql.dialect()))
        self.assertIn("ON CONFLICT", sql)
        self.assertIn("DO UPDATE SET", sql)
        self.assertIn("updated_at = now()", sql)

    def test_empty_upsert_does_not_execute(self):
        session = Mock()
        dataset = SimpleNamespace(id=uuid4())

        self.assertEqual(upsert_observations(session, dataset, []), 0)
        session.execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()
