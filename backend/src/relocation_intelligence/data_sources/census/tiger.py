from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

import shapefile

from relocation_intelligence.data_sources.census.omb import CensusSourceError


@dataclass(frozen=True)
class TIGERState:
    state_fips: str
    geoid: str
    name: str
    postal_code: str
    latitude: Decimal
    longitude: Decimal


@dataclass(frozen=True)
class TIGERCounty:
    state_fips: str
    county_fips: str
    geoid: str
    name: str
    latitude: Decimal
    longitude: Decimal


@dataclass(frozen=True)
class TIGERPlace:
    state_fips: str
    place_fips: str
    geoid: str
    name: str
    legal_statistical_name: str
    class_code: str
    functional_status: str
    geography_type: str
    latitude: Decimal
    longitude: Decimal


PLACE_CLASSIFICATIONS = {
    "C1": "place",
    "C2": "place",
    "C5": "place",
    "C6": "place",
    "C7": "place",
    "C8": "place",
    "C9": "place",
    "M2": "census_designated_place",
    "U1": "census_designated_place",
    "U2": "census_designated_place",
}


def _read_records(
    path: Path,
    required_fields: set[str],
) -> list[dict[str, object]]:
    if not path.is_file():
        raise CensusSourceError(f"TIGER shapefile not found: {path}")

    try:
        reader = shapefile.Reader(str(path))
    except Exception as exc:
        raise CensusSourceError(f"Unable to open TIGER shapefile: {path}") from exc

    try:
        fields = [field[0] for field in reader.fields[1:]]
        missing = required_fields - set(fields)

        if missing:
            raise CensusSourceError(f"TIGER shapefile is missing fields: {sorted(missing)}")

        records = []

        for record in reader.iterRecords():
            if len(fields) != len(record):
                raise CensusSourceError(f"TIGER field/record count mismatch in {path}")

            records.append(dict(zip(fields, record, strict=True)))

        return records
    finally:
        reader.close()


def _text(
    record: dict[str, object],
    field: str,
) -> str:
    value = record.get(field)

    if value is None:
        raise CensusSourceError(f"Missing TIGER field: {field}")

    result = str(value).strip()

    if not result:
        raise CensusSourceError(f"Empty TIGER field: {field}")

    return result


def _coordinate(
    record: dict[str, object],
    field: str,
    minimum: Decimal,
    maximum: Decimal,
) -> Decimal:
    value = _text(record, field)

    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise CensusSourceError(f"Invalid TIGER coordinate {field}: {value!r}") from exc

    if not result.is_finite() or not minimum <= result <= maximum:
        raise CensusSourceError(f"TIGER coordinate {field} is out of range: {value!r}")

    return result


def read_tiger_states(path: Path) -> tuple[TIGERState, ...]:
    """Read and validate 2026 TIGER/Line state-equivalent records."""
    required_fields = {
        "STATEFP",
        "GEOID",
        "STUSPS",
        "NAME",
        "INTPTLAT",
        "INTPTLON",
    }

    records = _read_records(path, required_fields)
    states: list[TIGERState] = []
    seen_geoids: set[str] = set()

    for record in records:
        state_fips = _text(record, "STATEFP")
        geoid = _text(record, "GEOID")

        if len(state_fips) != 2 or not state_fips.isdigit() or geoid != state_fips:
            raise CensusSourceError(f"Invalid TIGER state FIPS/GEOID: {state_fips!r}/{geoid!r}")

        if geoid in seen_geoids:
            raise CensusSourceError(f"Duplicate TIGER state GEOID: {geoid}")

        seen_geoids.add(geoid)

        states.append(
            TIGERState(
                state_fips=state_fips,
                geoid=geoid,
                name=_text(record, "NAME"),
                postal_code=_text(record, "STUSPS"),
                latitude=_coordinate(
                    record,
                    "INTPTLAT",
                    Decimal("-90"),
                    Decimal("90"),
                ),
                longitude=_coordinate(
                    record,
                    "INTPTLON",
                    Decimal("-180"),
                    Decimal("180"),
                ),
            )
        )

    if not states:
        raise CensusSourceError("TIGER state file contains no records")

    return tuple(sorted(states, key=lambda item: item.state_fips))


def read_tiger_places(
    path: Path,
    known_state_fips: set[str],
) -> tuple[TIGERPlace, ...]:
    required_fields = {
        "STATEFP",
        "PLACEFP",
        "GEOID",
        "NAME",
        "NAMELSAD",
        "CLASSFP",
        "FUNCSTAT",
        "INTPTLAT",
        "INTPTLON",
    }
    records = _read_records(path, required_fields)
    places = []
    seen_geoids = set()

    for record in records:
        state_fips = _text(record, "STATEFP")
        place_fips = _text(record, "PLACEFP")
        geoid = _text(record, "GEOID")
        class_code = _text(record, "CLASSFP")

        if len(state_fips) != 2 or state_fips not in known_state_fips:
            raise CensusSourceError(f"Invalid or unknown state FIPS in {path}: {state_fips}")

        if len(place_fips) != 5 or not place_fips.isdigit():
            raise CensusSourceError(f"Invalid place FIPS in {path}: {place_fips}")

        if geoid != f"{state_fips}{place_fips}":
            raise CensusSourceError(f"Invalid place GEOID in {path}: {geoid}")

        if geoid in seen_geoids:
            raise CensusSourceError(f"Duplicate place GEOID in {path}: {geoid}")

        if class_code not in PLACE_CLASSIFICATIONS:
            raise CensusSourceError(f"Unsupported PLACE classification in {path}: {class_code}")

        name = _text(record, "NAME")
        legal_statistical_name = _text(record, "NAMELSAD")
        functional_status = _text(record, "FUNCSTAT")

        try:
            latitude = Decimal(_text(record, "INTPTLAT"))
            longitude = Decimal(_text(record, "INTPTLON"))
        except InvalidOperation as exc:
            raise CensusSourceError(f"Invalid place coordinates in {path}: {geoid}") from exc

        if not latitude.is_finite() or not -90 <= latitude <= 90:
            raise CensusSourceError(f"Invalid place latitude in {path}: {latitude}")

        if not longitude.is_finite() or not -180 <= longitude <= 180:
            raise CensusSourceError(f"Invalid place longitude in {path}: {longitude}")

        seen_geoids.add(geoid)

        places.append(
            TIGERPlace(
                state_fips=state_fips,
                place_fips=place_fips,
                geoid=geoid,
                name=name,
                legal_statistical_name=legal_statistical_name,
                class_code=class_code,
                functional_status=functional_status,
                geography_type=PLACE_CLASSIFICATIONS[class_code],
                latitude=latitude,
                longitude=longitude,
            )
        )

    return tuple(sorted(places, key=lambda item: item.geoid))


def read_tiger_counties(
    path: Path,
    known_state_fips: set[str],
) -> tuple[TIGERCounty, ...]:
    """Read and validate 2026 TIGER/Line county-equivalent records."""
    required_fields = {
        "STATEFP",
        "COUNTYFP",
        "GEOID",
        "NAMELSAD",
        "INTPTLAT",
        "INTPTLON",
    }

    if not known_state_fips:
        raise CensusSourceError("State FIPS codes are required to validate counties")

    records = _read_records(path, required_fields)
    counties: list[TIGERCounty] = []
    seen_geoids: set[str] = set()

    for record in records:
        state_fips = _text(record, "STATEFP")
        county_fips = _text(record, "COUNTYFP")
        geoid = _text(record, "GEOID")

        if state_fips not in known_state_fips:
            raise CensusSourceError(f"Unknown state FIPS {state_fips!r} for county GEOID {geoid!r}")

        if (
            len(state_fips) != 2
            or not state_fips.isdigit()
            or len(county_fips) != 3
            or not county_fips.isdigit()
            or geoid != state_fips + county_fips
        ):
            raise CensusSourceError(
                f"Invalid TIGER county FIPS/GEOID: {state_fips!r}/{county_fips!r}/{geoid!r}"
            )

        if geoid in seen_geoids:
            raise CensusSourceError(f"Duplicate TIGER county GEOID: {geoid}")

        seen_geoids.add(geoid)

        counties.append(
            TIGERCounty(
                state_fips=state_fips,
                county_fips=county_fips,
                geoid=geoid,
                name=_text(record, "NAMELSAD"),
                latitude=_coordinate(
                    record,
                    "INTPTLAT",
                    Decimal("-90"),
                    Decimal("90"),
                ),
                longitude=_coordinate(
                    record,
                    "INTPTLON",
                    Decimal("-180"),
                    Decimal("180"),
                ),
            )
        )

    if not counties:
        raise CensusSourceError("TIGER county file contains no records")

    return tuple(sorted(counties, key=lambda item: item.geoid))
