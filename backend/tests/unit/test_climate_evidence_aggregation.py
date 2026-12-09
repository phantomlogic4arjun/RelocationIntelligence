import unittest

from relocation_intelligence.orchestration.service import (
    _aggregate_climate_evidence,
)


class ClimateEvidenceAggregationTests(unittest.TestCase):
    def test_aggregates_county_values_and_preserves_provenance(self):
        evidence = [
            {
                "evidence_id": "county-a",
                "indicator_code": "NOAA_TMPCCY",
                "unit": "degrees_fahrenheit",
                "period_start": "2024-01-01",
                "period_end": "2024-12-31",
                "annual_values": [[2024, 70.0]],
                "source_observation_count": 120,
            },
            {
                "evidence_id": "county-b",
                "indicator_code": "NOAA_TMPCCY",
                "unit": "degrees_fahrenheit",
                "period_start": "2024-01-01",
                "period_end": "2024-12-31",
                "annual_values": [[2024, 80.0]],
                "source_observation_count": 120,
            },
        ]

        result = _aggregate_climate_evidence(evidence)

        self.assertEqual(len(result), 1)
        aggregate = result[0]

        self.assertEqual(
            aggregate["annual_values"],
            [[2024, 75.0, 70.0, 80.0, 2]],
        )
        self.assertEqual(aggregate["county_count"], 2)
        self.assertEqual(
            aggregate["source_evidence_ids"],
            ["county-a", "county-b"],
        )
        self.assertEqual(aggregate["source_observation_count"], 240)
        self.assertTrue(aggregate["evidence_id"].startswith("summary:"))

    def test_keeps_indicators_separate(self):
        evidence = [
            {
                "evidence_id": "temperature",
                "indicator_code": "NOAA_TMPCCY",
                "unit": "degrees_fahrenheit",
                "period_start": "2024-01-01",
                "period_end": "2024-12-31",
                "annual_values": [[2024, 70.0]],
            },
            {
                "evidence_id": "precipitation",
                "indicator_code": "NOAA_PCPNCY",
                "unit": "inches",
                "period_start": "2024-01-01",
                "period_end": "2024-12-31",
                "annual_values": [[2024, 50.0]],
            },
        ]

        result = _aggregate_climate_evidence(evidence)

        self.assertEqual(len(result), 2)
        self.assertEqual(
            {item["indicator_code"] for item in result},
            {"NOAA_TMPCCY", "NOAA_PCPNCY"},
        )

    def test_empty_evidence_returns_empty_list(self):
        self.assertEqual(_aggregate_climate_evidence([]), [])


if __name__ == "__main__":
    unittest.main()
