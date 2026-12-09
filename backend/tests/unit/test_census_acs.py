import unittest
from decimal import Decimal

from relocation_intelligence.data_sources.census.acs import (
    API_VARIABLES,
    SPECIAL_VALUES,
    ACSSourceError,
    parse_acs_response,
    parse_census_value,
)


class TestParseCensusValue(unittest.TestCase):
    def test_parses_numeric_estimate(self):
        result = parse_census_value("1579706")

        self.assertEqual(result.value, Decimal("1579706"))
        self.assertIsNone(result.special_status)

    def test_parses_decimal_estimate(self):
        result = parse_census_value("35.3")

        self.assertEqual(result.value, Decimal("35.3"))
        self.assertIsNone(result.special_status)

    def test_parses_missing_value(self):
        for raw_value in (None, ""):
            with self.subTest(raw_value=raw_value):
                result = parse_census_value(raw_value)

                self.assertIsNone(result.value)
                self.assertEqual(result.special_status, "missing")

    def test_recognizes_all_census_special_values(self):
        for raw_value, expected_status in SPECIAL_VALUES.items():
            with self.subTest(raw_value=raw_value):
                result = parse_census_value(raw_value)

                self.assertIsNone(result.value)
                self.assertEqual(result.special_status, expected_status)

    def test_rejects_invalid_numeric_value(self):
        with self.assertRaises(ACSSourceError):
            parse_census_value("not-a-number")


class TestParseACSResponse(unittest.TestCase):
    def make_payload(self, geography_fields, overrides=None):
        headers = list(API_VARIABLES) + list(geography_fields)

        values = {
            "NAME": "Philadelphia County, Pennsylvania",
            "B01003_001E": "1579706",
            "B01003_001M": "-555555555",
            "B01002_001E": "35.3",
            "B01002_001M": "0.1",
            "B19013_001E": "61953",
            "B19013_001M": "919",
            "B25064_001E": "1397",
            "B25064_001M": "14",
            "B25077_001E": "243100",
            "B25077_001M": "2641",
            "B15003_001E": "1089070",
            "B15003_001M": "103",
            "B15003_022E": "213115",
            "B15003_022M": "4273",
            "B15003_023E": "115013",
            "B15003_023M": "3318",
            "B15003_024E": "33887",
            "B15003_024M": "1635",
            "B15003_025E": "23502",
            "B15003_025M": "1292",
            "B17001_001E": "1535671",
            "B17001_001M": "1154",
            "B17001_002E": "327969",
            "B17001_002M": "11336",
        }

        values.update(overrides or {})
        values.update(geography_fields)

        return [headers, [values[header] for header in headers]]

    def test_parses_county_record_and_geoid(self):
        payload = self.make_payload({"state": "42", "county": "101"})

        records = parse_acs_response(payload, "county")

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].geoid, "42101")
        self.assertEqual(
            records[0].name,
            "Philadelphia County, Pennsylvania",
        )
        self.assertEqual(
            records[0].values["B01003_001"].value,
            Decimal("1579706"),
        )

    def test_parses_estimate_and_margin_of_error(self):
        payload = self.make_payload({"state": "42", "county": "101"})

        record = parse_acs_response(payload, "county")[0]

        self.assertEqual(
            record.values["B01002_001"].value,
            Decimal("35.3"),
        )
        self.assertEqual(
            record.values["B01002_001_MOE"].value,
            Decimal("0.1"),
        )

    def test_preserves_special_margin_status(self):
        payload = self.make_payload({"state": "42", "county": "101"})

        record = parse_acs_response(payload, "county")[0]
        margin = record.values["B01003_001_MOE"]

        self.assertIsNone(margin.value)
        self.assertEqual(
            margin.special_status,
            "controlled_estimate_moe_unavailable",
        )

    def test_constructs_state_geoid(self):
        payload = self.make_payload({"state": "42"})

        record = parse_acs_response(payload, "state")[0]

        self.assertEqual(record.geoid, "42")

    def test_constructs_place_geoid(self):
        payload = self.make_payload({"state": "42", "place": "60000"})

        record = parse_acs_response(payload, "place")[0]

        self.assertEqual(record.geoid, "4260000")

    def test_constructs_metro_geoid(self):
        field = "metropolitan statistical area/micropolitan statistical area"
        payload = self.make_payload({field: "37980"})

        record = parse_acs_response(
            payload,
            "metropolitan_statistical_area",
        )[0]

        self.assertEqual(record.geoid, "37980")

    def test_rejects_empty_response(self):
        with self.assertRaises(ACSSourceError):
            parse_acs_response([], "county")

    def test_rejects_missing_columns(self):
        with self.assertRaises(ACSSourceError):
            parse_acs_response(
                [["NAME"], ["Philadelphia County"]],
                "county",
            )

    def test_rejects_malformed_row(self):
        payload = self.make_payload({"state": "42", "county": "101"})
        payload[1].pop()

        with self.assertRaises(ACSSourceError):
            parse_acs_response(payload, "county")

    def test_rejects_unsupported_geography(self):
        payload = self.make_payload({"state": "42"})

        with self.assertRaises(ACSSourceError):
            parse_acs_response(payload, "unsupported")


if __name__ == "__main__":
    unittest.main()
