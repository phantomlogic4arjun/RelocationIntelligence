import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import shapefile

from relocation_intelligence.data_sources.census.omb import (
    CensusSourceError,
)
from relocation_intelligence.data_sources.census.tiger import (
    read_tiger_counties,
    read_tiger_places,
    read_tiger_states,
)


class TestTIGERReaders(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.base_path = Path(self.temp_dir.name)

    def _write_shapefile(
        self,
        filename: str,
        fields: tuple[tuple[str, int], ...],
        rows: tuple[tuple[str, ...], ...],
    ) -> Path:
        path = self.base_path / filename
        writer = shapefile.Writer(
            str(path),
            shapeType=shapefile.POINT,
        )

        for field_name, width in fields:
            writer.field(field_name, "C", size=width)

        for row in rows:
            writer.point(0, 0)
            writer.record(*row)

        writer.close()
        return path.with_suffix(".shp")

    def _place_fields(self) -> tuple[tuple[str, int], ...]:
        return (
            ("STATEFP", 2),
            ("PLACEFP", 5),
            ("GEOID", 7),
            ("NAME", 60),
            ("NAMELSAD", 100),
            ("CLASSFP", 2),
            ("FUNCSTAT", 1),
            ("INTPTLAT", 20),
            ("INTPTLON", 20),
        )

    def test_reads_states_and_preserves_fips(self) -> None:
        path = self._write_shapefile(
            "states",
            (
                ("STATEFP", 2),
                ("GEOID", 2),
                ("NAME", 40),
                ("STUSPS", 2),
                ("INTPTLAT", 20),
                ("INTPTLON", 20),
            ),
            (
                ("01", "01", "Alabama", "AL", "32.7395785", "-86.8434469"),
                ("42", "42", "Pennsylvania", "PA", "40.9046042", "-77.8275233"),
            ),
        )

        states = read_tiger_states(path)

        self.assertEqual(len(states), 2)
        self.assertEqual(states[0].state_fips, "01")
        self.assertEqual(states[0].geoid, "01")
        self.assertEqual(states[0].name, "Alabama")
        self.assertEqual(states[0].postal_code, "AL")
        self.assertEqual(states[0].latitude, Decimal("32.7395785"))
        self.assertEqual(states[1].state_fips, "42")

    def test_rejects_invalid_state_fips(self) -> None:
        path = self._write_shapefile(
            "invalid_states",
            (
                ("STATEFP", 2),
                ("GEOID", 2),
                ("NAME", 40),
                ("STUSPS", 2),
                ("INTPTLAT", 20),
                ("INTPTLON", 20),
            ),
            (("1", "1", "Alabama", "AL", "32.7", "-86.8"),),
        )

        with self.assertRaises(CensusSourceError):
            read_tiger_states(path)

    def test_reads_counties_and_preserves_fips(self) -> None:
        path = self._write_shapefile(
            "counties",
            (
                ("STATEFP", 2),
                ("COUNTYFP", 3),
                ("GEOID", 5),
                ("NAMELSAD", 60),
                ("INTPTLAT", 20),
                ("INTPTLON", 20),
            ),
            (("42", "029", "42029", "Chester County", "39.9740287", "-75.7497512"),),
        )

        counties = read_tiger_counties(path, {"42"})

        self.assertEqual(len(counties), 1)
        self.assertEqual(counties[0].state_fips, "42")
        self.assertEqual(counties[0].county_fips, "029")
        self.assertEqual(counties[0].geoid, "42029")
        self.assertEqual(counties[0].name, "Chester County")
        self.assertEqual(counties[0].latitude, Decimal("39.9740287"))

    def test_rejects_county_with_unknown_state(self) -> None:
        path = self._write_shapefile(
            "unknown_state_county",
            (
                ("STATEFP", 2),
                ("COUNTYFP", 3),
                ("GEOID", 5),
                ("NAMELSAD", 60),
                ("INTPTLAT", 20),
                ("INTPTLON", 20),
            ),
            (("42", "029", "42029", "Chester County", "39.9740287", "-75.7497512"),),
        )

        with self.assertRaises(CensusSourceError):
            read_tiger_counties(path, {"06"})

    def test_reads_all_supported_place_classifications(self) -> None:
        classifications = (
            ("C1", "place"),
            ("C2", "place"),
            ("C5", "place"),
            ("C6", "place"),
            ("C7", "place"),
            ("C8", "place"),
            ("C9", "place"),
            ("M2", "census_designated_place"),
            ("U1", "census_designated_place"),
            ("U2", "census_designated_place"),
        )

        rows = tuple(
            (
                "42",
                f"{index:05d}",
                f"42{index:05d}",
                f"Test Place {code}",
                f"Test Place {code}",
                code,
                "A",
                "39.9740287",
                "-75.7497512",
            )
            for index, (code, _) in enumerate(classifications, start=1)
        )

        path = self._write_shapefile(
            "places",
            self._place_fields(),
            rows,
        )

        places = read_tiger_places(path, {"42"})

        self.assertEqual(len(places), 10)

        actual_classifications = {place.class_code: place.geography_type for place in places}

        self.assertEqual(actual_classifications, dict(classifications))

    def test_reads_places_and_preserves_fips_and_coordinates(self) -> None:
        path = self._write_shapefile(
            "single_place",
            self._place_fields(),
            (
                (
                    "42",
                    "60000",
                    "4260000",
                    "Philadelphia",
                    "Philadelphia city",
                    "C1",
                    "A",
                    "39.9525839",
                    "-75.1636192",
                ),
            ),
        )

        places = read_tiger_places(path, {"42"})

        self.assertEqual(len(places), 1)
        self.assertEqual(places[0].state_fips, "42")
        self.assertEqual(places[0].place_fips, "60000")
        self.assertEqual(places[0].geoid, "4260000")
        self.assertEqual(places[0].name, "Philadelphia")
        self.assertEqual(places[0].class_code, "C1")
        self.assertEqual(places[0].functional_status, "A")
        self.assertEqual(places[0].geography_type, "place")
        self.assertEqual(places[0].latitude, Decimal("39.9525839"))
        self.assertEqual(places[0].longitude, Decimal("-75.1636192"))

    def test_rejects_place_with_unknown_state(self) -> None:
        path = self._write_shapefile(
            "unknown_state_place",
            self._place_fields(),
            (
                (
                    "42",
                    "60000",
                    "4260000",
                    "Philadelphia",
                    "Philadelphia city",
                    "C1",
                    "A",
                    "39.9525839",
                    "-75.1636192",
                ),
            ),
        )

        with self.assertRaises(CensusSourceError):
            read_tiger_places(path, {"06"})

    def test_rejects_invalid_place_geoid(self) -> None:
        path = self._write_shapefile(
            "invalid_place_geoid",
            self._place_fields(),
            (
                (
                    "42",
                    "60000",
                    "4260001",
                    "Philadelphia",
                    "Philadelphia city",
                    "C1",
                    "A",
                    "39.9525839",
                    "-75.1636192",
                ),
            ),
        )

        with self.assertRaises(CensusSourceError):
            read_tiger_places(path, {"42"})

    def test_rejects_unsupported_place_classification(self) -> None:
        path = self._write_shapefile(
            "unsupported_place_class",
            self._place_fields(),
            (
                (
                    "42",
                    "60000",
                    "4260000",
                    "Philadelphia",
                    "Philadelphia city",
                    "C3",
                    "A",
                    "39.9525839",
                    "-75.1636192",
                ),
            ),
        )

        with self.assertRaises(CensusSourceError):
            read_tiger_places(path, {"42"})

    def test_rejects_invalid_place_coordinates(self) -> None:
        path = self._write_shapefile(
            "invalid_place_coordinates",
            self._place_fields(),
            (
                (
                    "42",
                    "60000",
                    "4260000",
                    "Philadelphia",
                    "Philadelphia city",
                    "C1",
                    "A",
                    "not-a-number",
                    "-75.1636192",
                ),
            ),
        )

        with self.assertRaises(CensusSourceError):
            read_tiger_places(path, {"42"})

    def test_rejects_duplicate_place_geoids(self) -> None:
        row = (
            "42",
            "60000",
            "4260000",
            "Philadelphia",
            "Philadelphia city",
            "C1",
            "A",
            "39.9525839",
            "-75.1636192",
        )

        path = self._write_shapefile(
            "duplicate_places",
            self._place_fields(),
            (row, row),
        )

        with self.assertRaises(CensusSourceError):
            read_tiger_places(path, {"42"})

    def test_rejects_missing_required_fields(self) -> None:
        path = self._write_shapefile(
            "incomplete_states",
            (
                ("STATEFP", 2),
                ("NAME", 40),
            ),
            (("42", "Pennsylvania"),),
        )

        with self.assertRaises(CensusSourceError):
            read_tiger_states(path)


if __name__ == "__main__":
    unittest.main()
