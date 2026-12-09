import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

from relocation_intelligence.data_sources.census.omb import (
    CensusSourceError,
    read_omb_delineation,
)

HEADERS = [
    "CBSA Code",
    "Metropolitan Division Code",
    "CSA Code",
    "CBSA Title",
    "Metropolitan/Micropolitan Statistical Area",
    "Metropolitan Division Title",
    "CSA Title",
    "County/County Equivalent",
    "State Name",
    "FIPS State Code",
    "FIPS County Code",
    "Central/Outlying County",
]


class TestOMBDelineation(unittest.TestCase):
    def create_workbook(self, rows):
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)

        path = Path(temporary_directory.name) / "list1.xlsx"

        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "List 1"
        sheet.append(["Table with row headers"])
        sheet.append(["List 1. Test delineation"])
        sheet.append(HEADERS)

        for row in rows:
            sheet.append(row)

        workbook.save(path)
        return path

    def valid_row(
        self,
        code="10180",
        county="Taylor County",
        county_fips="441",
        designation="Central",
    ):
        return [
            code,
            None,
            None,
            "Abilene, TX",
            "Metropolitan Statistical Area",
            None,
            None,
            county,
            "Texas",
            "48",
            county_fips,
            designation,
        ]

    def test_reads_cbsa_and_county_membership(self):
        path = self.create_workbook(
            [
                self.valid_row(),
                self.valid_row(
                    county="Jones County",
                    county_fips="253",
                    designation="Outlying",
                ),
            ]
        )

        result = read_omb_delineation(path)

        self.assertEqual(len(result.cbsas), 1)
        self.assertEqual(len(result.memberships), 2)
        self.assertEqual(
            result.cbsas[0].geography_type,
            "metropolitan_statistical_area",
        )
        self.assertEqual(
            result.memberships[0].county_geoid,
            "48253",
        )

    def test_preserves_leading_zeroes_in_fips(self):
        path = self.create_workbook(
            [
                self.valid_row(
                    code="10100",
                    county="Brown County",
                    county_fips="013",
                )
            ]
        )

        result = read_omb_delineation(path)

        self.assertEqual(
            result.memberships[0].county_geoid,
            "48013",
        )

    def test_rejects_incomplete_data_row(self):
        row = self.valid_row()
        row[7] = None
        path = self.create_workbook([row])

        with self.assertRaises(CensusSourceError):
            read_omb_delineation(path)

    def test_rejects_duplicate_cbsa_county_membership(self):
        row = self.valid_row()
        path = self.create_workbook([row, row])

        with self.assertRaises(CensusSourceError):
            read_omb_delineation(path)

    def test_ignores_source_notes(self):
        path = self.create_workbook(
            [
                self.valid_row(),
                ["Note: OMB delineation standards"],
                ["Source: U.S. Census Bureau"],
            ]
        )

        result = read_omb_delineation(path)

        self.assertEqual(len(result.cbsas), 1)
        self.assertEqual(len(result.memberships), 1)


if __name__ == "__main__":
    unittest.main()
