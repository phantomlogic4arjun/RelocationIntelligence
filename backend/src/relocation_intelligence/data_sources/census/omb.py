from dataclasses import dataclass
from pathlib import Path

from openpyxl import load_workbook


class CensusSourceError(ValueError):
    """Raised when a Census reference file is invalid or unexpected."""


@dataclass(frozen=True)
class CBSARecord:
    code: str
    title: str
    geography_type: str


@dataclass(frozen=True)
class CBSACountyMembership:
    cbsa_code: str
    county_geoid: str
    county_name: str
    state_name: str
    designation: str


@dataclass(frozen=True)
class OMBDelimitation:
    cbsas: tuple[CBSARecord, ...]
    memberships: tuple[CBSACountyMembership, ...]


def _text(value: object, field: str, row_number: int) -> str:
    if value is None:
        raise CensusSourceError(f"Missing {field} in OMB workbook row {row_number}")

    result = str(value).strip()
    if not result:
        raise CensusSourceError(f"Empty {field} in OMB workbook row {row_number}")

    return result


def _fips(value: object, width: int, field: str, row_number: int) -> str:
    result = _text(value, field, row_number)

    if result.isdigit():
        result = result.zfill(width)

    if len(result) != width or not result.isdigit():
        raise CensusSourceError(f"Invalid {field} {result!r} in OMB workbook row {row_number}")

    return result


def read_omb_delineation(path: Path) -> OMBDelimitation:
    """Read and validate the July 2023 OMB CBSA delineation workbook."""
    if not path.is_file():
        raise CensusSourceError(f"OMB workbook not found: {path}")

    workbook = load_workbook(path, read_only=True, data_only=True)

    try:
        if "List 1" not in workbook.sheetnames:
            raise CensusSourceError("OMB workbook is missing the 'List 1' sheet")

        sheet = workbook["List 1"]
        headers = next(
            sheet.iter_rows(min_row=3, max_row=3, values_only=True),
            None,
        )

        expected_headers = (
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
        )

        if headers is None or tuple(headers) != expected_headers:
            raise CensusSourceError("Unexpected OMB workbook column layout")

        cbsas: dict[str, CBSARecord] = {}
        memberships: list[CBSACountyMembership] = []
        seen_memberships: set[tuple[str, str]] = set()

        for row_number, row in enumerate(
            sheet.iter_rows(min_row=4, values_only=True),
            4,
        ):
            if not row or all(value is None for value in row):
                continue

            # The source workbook ends with explanatory notes in column A.
            if isinstance(row[0], str) and row[0].startswith(("Note:", "Source:")):
                continue

            if len(row) < 12:
                raise CensusSourceError(f"Incomplete OMB workbook row {row_number}")

            code = _fips(row[0], 5, "CBSA code", row_number)
            title = _text(row[3], "CBSA title", row_number)
            classification = _text(row[4], "CBSA classification", row_number)

            if classification == "Metropolitan Statistical Area":
                geography_type = "metropolitan_statistical_area"
            elif classification == "Micropolitan Statistical Area":
                geography_type = "micropolitan_statistical_area"
            else:
                raise CensusSourceError(
                    f"Unexpected CBSA classification {classification!r} in row {row_number}"
                )

            record = CBSARecord(
                code=code,
                title=title,
                geography_type=geography_type,
            )

            existing = cbsas.get(code)
            if existing is not None and existing != record:
                raise CensusSourceError(f"Conflicting definitions for CBSA {code}")
            cbsas[code] = record

            state_fips = _fips(row[9], 2, "state FIPS code", row_number)
            county_fips = _fips(row[10], 3, "county FIPS code", row_number)
            county_geoid = state_fips + county_fips

            membership = CBSACountyMembership(
                cbsa_code=code,
                county_geoid=county_geoid,
                county_name=_text(row[7], "county name", row_number),
                state_name=_text(row[8], "state name", row_number),
                designation=_text(row[11], "county designation", row_number),
            )

            if membership.designation not in ("Central", "Outlying"):
                raise CensusSourceError(
                    f"Unexpected county designation {membership.designation!r} in row {row_number}"
                )

            membership_key = (code, county_geoid)
            if membership_key in seen_memberships:
                raise CensusSourceError(f"Duplicate CBSA/county membership {code}/{county_geoid}")

            seen_memberships.add(membership_key)
            memberships.append(membership)

        if not cbsas or not memberships:
            raise CensusSourceError("OMB workbook contains no usable records")

        return OMBDelimitation(
            cbsas=tuple(sorted(cbsas.values(), key=lambda item: item.code)),
            memberships=tuple(
                sorted(
                    memberships,
                    key=lambda item: (item.cbsa_code, item.county_geoid),
                )
            ),
        )
    finally:
        workbook.close()
