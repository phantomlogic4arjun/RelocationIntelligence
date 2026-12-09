import tempfile
import unittest
from pathlib import Path

from relocation_intelligence.data_sources.bls.laus import (
    LAUSSourceError,
    load_laus_catalog,
)


class TestLoadLAUSCatalog(unittest.TestCase):
    def write_catalogs(self, directory, *, series_override=None):
        files = {
            "la.area": (
                "area_type_code\tarea_code\tarea_text\tdisplay_level\t"
                "selectable\tsort_sequence\n"
                "F\tCN4209100000000\tMontgomery County, PA\t1\tT\t1\n"
            ),
            "la.area_type": ("area_type_code\tareatype_text\nF\tCounties and equivalents\n"),
            "la.series": (
                "series_id\tarea_type_code\tarea_code\tmeasure_code\t"
                "seasonal\tsrd_code\tseries_title\tfootnote_codes\t"
                "begin_year\tbegin_period\tend_year\tend_period\n"
                + (
                    series_override
                    or "LAUCN420910000000003\tF\tCN4209100000000\t"
                    "03\tU\t00\tUnemployment Rate\tP\t1990\tM01\t"
                    "2026\tM09\n"
                )
            ),
            "la.measure": ("measure_code\tmeasure_text\n03\tunemployment rate\n"),
            "la.period": (
                "period\tperiod_abbr\tperiod_name\n"
                "M01\tJAN\tJanuary\n"
                "M09\tSEP\tSeptember\n"
                "M13\tANN\tAnnual Average\n"
            ),
            "la.footnote": ("footnote_code\tfootnote_text\nP\tPreliminary\n"),
        }

        for filename, content in files.items():
            (directory / filename).write_text(content, encoding="utf-8")

    def test_loads_catalog_and_preserves_codes_and_footnotes(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            self.write_catalogs(directory)

            catalog = load_laus_catalog(directory)

        self.assertEqual(len(catalog.areas), 1)
        self.assertEqual(len(catalog.series), 1)
        series = next(iter(catalog.series.values()))
        self.assertEqual(series.measure_code, "03")
        self.assertEqual(series.begin_period, "M01")
        self.assertEqual(series.footnote_codes, ("P",))
        self.assertEqual(catalog.areas[series.area_code].area_text, "Montgomery County, PA")

    def test_rejects_missing_catalog_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(LAUSSourceError):
                load_laus_catalog(temporary)

    def test_rejects_unknown_area_reference(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            self.write_catalogs(
                directory,
                series_override=(
                    "LAUCN420910000000003\tF\tUNKNOWN\t03\tU\t00\t"
                    "Unemployment Rate\tP\t1990\tM01\t2026\tM09\n"
                ),
            )
            with self.assertRaisesRegex(LAUSSourceError, "unknown area"):
                load_laus_catalog(directory)

    def test_rejects_area_type_mismatch(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            self.write_catalogs(
                directory,
                series_override=(
                    "LAUCN420910000000003\tA\tCN4209100000000\t03\tU\t"
                    "00\tUnemployment Rate\tP\t1990\tM01\t2026\tM09\n"
                ),
            )
            with self.assertRaisesRegex(LAUSSourceError, "does not match"):
                load_laus_catalog(directory)

    def test_rejects_unknown_measure(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            self.write_catalogs(
                directory,
                series_override=(
                    "LAUCN420910000000003\tF\tCN4209100000000\t99\tU\t"
                    "00\tUnemployment Rate\tP\t1990\tM01\t2026\tM09\n"
                ),
            )
            with self.assertRaisesRegex(LAUSSourceError, "unknown measure"):
                load_laus_catalog(directory)

    def test_rejects_unknown_seasonal_code(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            self.write_catalogs(
                directory,
                series_override=(
                    "LAUCN420910000000003\tF\tCN4209100000000\t03\tX\t"
                    "00\tUnemployment Rate\tP\t1990\tM01\t2026\tM09\n"
                ),
            )
            with self.assertRaisesRegex(LAUSSourceError, "seasonal code"):
                load_laus_catalog(directory)

    def test_rejects_unknown_footnote(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            self.write_catalogs(
                directory,
                series_override=(
                    "LAUCN420910000000003\tF\tCN4209100000000\t03\tU\t"
                    "00\tUnemployment Rate\tZ\t1990\tM01\t2026\tM09\n"
                ),
            )
            with self.assertRaisesRegex(LAUSSourceError, "unknown footnotes"):
                load_laus_catalog(directory)

    def test_rejects_unknown_period(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            self.write_catalogs(
                directory,
                series_override=(
                    "LAUCN420910000000003\tF\tCN4209100000000\t03\tU\t"
                    "00\tUnemployment Rate\tP\t1990\tM14\t2026\tM09\n"
                ),
            )
            with self.assertRaisesRegex(LAUSSourceError, "period code"):
                load_laus_catalog(directory)

    def test_rejects_end_period_before_begin_period(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            self.write_catalogs(
                directory,
                series_override=(
                    "LAUCN420910000000003\tF\tCN4209100000000\t03\tU\t"
                    "00\tUnemployment Rate\tP\t2026\tM09\t1990\tM01\n"
                ),
            )
            with self.assertRaisesRegex(LAUSSourceError, "ends before"):
                load_laus_catalog(directory)

    def test_rejects_duplicate_series_id(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            self.write_catalogs(
                directory,
                series_override=(
                    "LAUCN420910000000003\tF\tCN4209100000000\t03\tU\t"
                    "00\tUnemployment Rate\tP\t1990\tM01\t2026\tM09\n"
                    "LAUCN420910000000003\tF\tCN4209100000000\t03\tU\t"
                    "00\tUnemployment Rate\tP\t1990\tM01\t2026\tM09\n"
                ),
            )
            with self.assertRaisesRegex(LAUSSourceError, "duplicate series_id"):
                load_laus_catalog(directory)


if __name__ == "__main__":
    unittest.main()
