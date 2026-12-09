"""Tests for NOAA nClimDiv parsing."""

import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from relocation_intelligence.data_sources.noaa.nclimdiv import (
    NClimDivSourceError,
    iter_nclimdiv_records,
    parse_nclimdiv_record,
)


def make_record(
    state="36",
    county="101",
    element="02",
    year="2024",
    values=None,
):
    if values is None:
        values = ["  55.50"] * 12

    return state + county + element + year + "".join(f"{value:>7}" for value in values) + "   "


class TestNClimDivParser(unittest.TestCase):
    def test_parses_temperature_and_converts_state_fips(self):
        record = parse_nclimdiv_record(
            make_record(),
            expected_element="02",
        )

        self.assertEqual(record.state_fips, "42")
        self.assertEqual(record.county_fips, "101")
        self.assertEqual(record.geoid, "42101")
        self.assertEqual(record.year, 2024)
        self.assertEqual(record.values[0], Decimal("55.50"))
        self.assertEqual(len(record.values), 12)

    def test_parses_new_jersey_state_code(self):
        record = parse_nclimdiv_record(
            make_record(state="28", county="007"),
            expected_element="02",
        )

        self.assertEqual(record.state_fips, "34")
        self.assertEqual(record.geoid, "34007")

    def test_parses_precipitation(self):
        record = parse_nclimdiv_record(
            make_record(
                element="01",
                values=["  7.03"] * 12,
            ),
            expected_element="01",
        )

        self.assertEqual(record.values[0], Decimal("7.03"))

    def test_temperature_missing_value_becomes_none(self):
        values = ["  55.50"] * 12
        values[2] = "-99.90"

        record = parse_nclimdiv_record(
            make_record(values=values),
            expected_element="02",
        )

        self.assertIsNone(record.values[2])

    def test_precipitation_missing_value_becomes_none(self):
        values = ["   7.03"] * 12
        values[4] = "  -9.99"

        record = parse_nclimdiv_record(
            make_record(element="01", values=values),
            expected_element="01",
        )

        self.assertIsNone(record.values[4])

    def test_rejects_unknown_state_code(self):
        with self.assertRaises(NClimDivSourceError):
            parse_nclimdiv_record(
                make_record(state="99"),
                expected_element="02",
            )

    def test_rejects_wrong_element(self):
        with self.assertRaises(NClimDivSourceError):
            parse_nclimdiv_record(
                make_record(element="01"),
                expected_element="02",
            )

    def test_rejects_invalid_year(self):
        with self.assertRaises(NClimDivSourceError):
            parse_nclimdiv_record(
                make_record(year="abcd"),
                expected_element="02",
            )

    def test_rejects_invalid_numeric_value(self):
        values = ["  55.50"] * 12
        values[0] = "invalid"

        with self.assertRaises(NClimDivSourceError):
            parse_nclimdiv_record(
                make_record(values=values),
                expected_element="02",
            )

    def test_rejects_wrong_record_length(self):
        with self.assertRaises(NClimDivSourceError):
            parse_nclimdiv_record(
                make_record().strip(),
                expected_element="02",
            )

    def test_streams_records_from_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.txt"
            path.write_text(
                make_record() + "\n" + make_record(year="2023") + "\n",
                encoding="ascii",
            )

            records = list(iter_nclimdiv_records(path, "02"))

        self.assertEqual(len(records), 2)
        self.assertEqual([record.year for record in records], [2024, 2023])


if __name__ == "__main__":
    unittest.main()
