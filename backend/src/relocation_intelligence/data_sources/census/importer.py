import argparse
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from relocation_intelligence.data_sources.census.omb import (
    CensusSourceError,
    read_omb_delineation,
)
from relocation_intelligence.data_sources.census.tiger import (
    read_tiger_counties,
    read_tiger_places,
    read_tiger_states,
)
from relocation_intelligence.infrastructure.database.models import (
    Dataset,
    DataSource,
    Geography,
    GeographyRelationship,
)
from relocation_intelligence.infrastructure.database.session import (
    get_session_factory,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[5]
REFERENCE_ROOT = REPOSITORY_ROOT / "data" / "reference" / "census"
TIGER_VINTAGES = ("2024", "2026")
TIGER_SOURCE_CODE = "census_tiger_line"
OMB_SOURCE_CODE = "omb_cbsa_delineations"
CONTAINS = "contains"


def load_tiger_vintage(vintage: str):
    tiger_root = REFERENCE_ROOT / f"tiger{vintage}"

    states = read_tiger_states(tiger_root / "states" / f"tl_{vintage}_us_state.shp")

    known_state_fips = {state.state_fips for state in states}

    counties = read_tiger_counties(
        tiger_root / "counties" / f"tl_{vintage}_us_county.shp",
        known_state_fips,
    )

    place_files = sorted((tiger_root / "places").glob(f"tl_{vintage}_*_place.shp"))

    if len(place_files) != len(known_state_fips):
        raise CensusSourceError(
            f"Expected {len(known_state_fips)} {vintage} PLACE files, found {len(place_files)}"
        )

    place_file_fips = {path.stem.split("_")[2] for path in place_files}

    if place_file_fips != known_state_fips:
        raise CensusSourceError(
            f"{vintage} PLACE files do not cover exactly the TIGER state FIPS codes"
        )

    places = []

    for path in place_files:
        places.extend(read_tiger_places(path, known_state_fips))

    place_geoids = [place.geoid for place in places]

    if len(place_geoids) != len(set(place_geoids)):
        raise CensusSourceError(f"Duplicate {vintage} PLACE GEOIDs found across state files")

    return states, counties, tuple(places)


def load_reference_data():
    tiger_data = {vintage: load_tiger_vintage(vintage) for vintage in TIGER_VINTAGES}

    omb = read_omb_delineation(REFERENCE_ROOT / "list1_2023.xlsx")

    cbsa_codes = {cbsa.code for cbsa in omb.cbsas}

    for vintage, (_, counties, _) in tiger_data.items():
        county_geoids = {county.geoid for county in counties}

        for membership in omb.memberships:
            if membership.county_geoid not in county_geoids:
                raise CensusSourceError(
                    f"OMB county {membership.county_geoid} is missing "
                    f"from the TIGER {vintage} county data"
                )

            if membership.cbsa_code not in cbsa_codes:
                raise CensusSourceError(
                    f"OMB membership references unknown CBSA {membership.cbsa_code}"
                )

    return tiger_data, omb


def build_geography_specs(tiger_data, omb):
    specs = []

    specs.append(
        {
            "geography_type": "country",
            "geoid": "US",
            "vintage": "2026",
            "name": "United States",
            "parent_key": None,
            "state_fips": None,
            "county_fips": None,
            "latitude": None,
            "longitude": None,
            "metadata_json": {
                "source_code": TIGER_SOURCE_CODE,
                "dataset_code": "tiger_2026_states",
                "vintage": "2026",
            },
        }
    )

    for vintage, (states, counties, places) in tiger_data.items():
        for state in states:
            specs.append(
                {
                    "geography_type": "state",
                    "geoid": state.geoid,
                    "vintage": vintage,
                    "name": state.name,
                    "parent_key": ("country", "US", "2026"),
                    "state_fips": state.state_fips,
                    "county_fips": None,
                    "latitude": state.latitude,
                    "longitude": state.longitude,
                    "metadata_json": {
                        "source_code": TIGER_SOURCE_CODE,
                        "dataset_code": f"tiger_{vintage}_states",
                        "vintage": vintage,
                        "postal_code": state.postal_code,
                    },
                }
            )

        for county in counties:
            specs.append(
                {
                    "geography_type": "county",
                    "geoid": county.geoid,
                    "vintage": vintage,
                    "name": county.name,
                    "parent_key": ("state", county.state_fips, vintage),
                    "state_fips": county.state_fips,
                    "county_fips": county.county_fips,
                    "latitude": county.latitude,
                    "longitude": county.longitude,
                    "metadata_json": {
                        "source_code": TIGER_SOURCE_CODE,
                        "dataset_code": f"tiger_{vintage}_counties",
                        "vintage": vintage,
                    },
                }
            )

        for place in places:
            specs.append(
                {
                    "geography_type": place.geography_type,
                    "geoid": place.geoid,
                    "vintage": vintage,
                    "name": place.name,
                    "parent_key": ("state", place.state_fips, vintage),
                    "state_fips": place.state_fips,
                    "county_fips": None,
                    "latitude": place.latitude,
                    "longitude": place.longitude,
                    "metadata_json": {
                        "source_code": TIGER_SOURCE_CODE,
                        "dataset_code": f"tiger_{vintage}_places",
                        "vintage": vintage,
                        "place_fips": place.place_fips,
                        "legal_statistical_name": place.legal_statistical_name,
                        "class_code": place.class_code,
                        "functional_status": place.functional_status,
                    },
                }
            )

    for cbsa in omb.cbsas:
        specs.append(
            {
                "geography_type": cbsa.geography_type,
                "geoid": cbsa.code,
                "vintage": "2023",
                "name": cbsa.title,
                "parent_key": ("country", "US", "2026"),
                "state_fips": None,
                "county_fips": None,
                "latitude": None,
                "longitude": None,
                "metadata_json": {
                    "source_code": OMB_SOURCE_CODE,
                    "dataset_code": "omb_cbsa_delineations",
                    "vintage": "2023",
                },
            }
        )

    return specs


def build_relationship_specs(omb):
    specs = []

    for membership in omb.memberships:
        for county_vintage in TIGER_VINTAGES:
            specs.append(
                {
                    "source_geoid": membership.cbsa_code,
                    "source_vintage": "2023",
                    "target_geoid": membership.county_geoid,
                    "target_vintage": county_vintage,
                    "metadata_json": {
                        "source_code": OMB_SOURCE_CODE,
                        "dataset_code": "omb_cbsa_delineations",
                        "vintage": "2023",
                        "county_vintage": county_vintage,
                        "designation": membership.designation,
                        "county_name": membership.county_name,
                        "state_name": membership.state_name,
                    },
                }
            )

    return specs


def register_sources_and_datasets(session: Session):
    source_definitions = [
        {
            "code": TIGER_SOURCE_CODE,
            "name": "TIGER/Line",
            "publisher": "U.S. Census Bureau",
            "base_url": "https://www2.census.gov/geo/tiger/",
            "description": (
                "TIGER/Line state, county, and place geography files for 2024 and 2026."
            ),
        },
        {
            "code": OMB_SOURCE_CODE,
            "name": "CBSA Delineation Files",
            "publisher": "U.S. Office of Management and Budget",
            "base_url": (
                "https://www.census.gov/programs-surveys/"
                "metro-micro/geographies/reference-files.html"
            ),
            "description": (
                "July 2023 metropolitan and micropolitan statistical "
                "area delineations and county memberships."
            ),
        },
    ]

    sources = {source.code: source for source in session.scalars(select(DataSource)).all()}

    for definition in source_definitions:
        source = sources.get(definition["code"])

        if source is None:
            source = DataSource(**definition)
            session.add(source)
            sources[definition["code"]] = source
        else:
            for field, value in definition.items():
                setattr(source, field, value)

    session.flush()

    dataset_definitions = []

    for vintage in TIGER_VINTAGES:
        dataset_definitions.extend(
            [
                (
                    TIGER_SOURCE_CODE,
                    f"tiger_{vintage}_states",
                    f"{vintage} TIGER/Line State and State-Equivalent Geographies",
                    vintage,
                    "state",
                    (
                        "https://www2.census.gov/geo/tiger/"
                        f"TIGER{vintage}/STATE/tl_{vintage}_us_state.zip"
                    ),
                    "All 56 state and state-equivalent records.",
                ),
                (
                    TIGER_SOURCE_CODE,
                    f"tiger_{vintage}_counties",
                    f"{vintage} TIGER/Line Counties and County Equivalents",
                    vintage,
                    "county",
                    (
                        "https://www2.census.gov/geo/tiger/"
                        f"TIGER{vintage}/COUNTY/tl_{vintage}_us_county.zip"
                    ),
                    "All 3,235 county and county-equivalent records.",
                ),
                (
                    TIGER_SOURCE_CODE,
                    f"tiger_{vintage}_places",
                    f"{vintage} TIGER/Line Places",
                    vintage,
                    None,
                    (f"https://www2.census.gov/geo/tiger/TIGER{vintage}/PLACE/"),
                    "State-based incorporated-place and census-designated-place files.",
                ),
            ]
        )

    dataset_definitions.append(
        (
            OMB_SOURCE_CODE,
            "omb_cbsa_delineations",
            "July 2023 OMB CBSA Delineations",
            "2023",
            None,
            (
                "https://www2.census.gov/programs-surveys/metro-micro/"
                "geographies/reference-files/2023/delineation-files/"
                "list1_2023.xlsx"
            ),
            "Metropolitan and micropolitan statistical areas and their county memberships.",
        )
    )

    datasets = {
        (dataset.data_source_id, dataset.dataset_code, dataset.vintage): dataset
        for dataset in session.scalars(select(Dataset)).all()
    }

    for (
        source_code,
        dataset_code,
        name,
        vintage,
        geography_type,
        source_url,
        coverage_notes,
    ) in dataset_definitions:
        source = sources[source_code]
        key = (source.id, dataset_code, vintage)
        dataset = datasets.get(key)

        values = {
            "data_source_id": source.id,
            "dataset_code": dataset_code,
            "name": name,
            "vintage": vintage,
            "geography_type": geography_type,
            "source_url": source_url,
            "coverage_notes": coverage_notes,
            "metadata_json": {
                "import_method": "census_geography_importer",
            },
        }

        if dataset is None:
            dataset = Dataset(**values)
            session.add(dataset)
            datasets[key] = dataset
        else:
            for field, value in values.items():
                if field == "metadata_json":
                    dataset.metadata_json = {
                        **(dataset.metadata_json or {}),
                        **value,
                    }
                else:
                    setattr(dataset, field, value)

    session.flush()


def upsert_geographies(session: Session, specs):
    geographies = {
        (geography.geography_type, geography.geoid, geography.vintage): geography
        for geography in session.scalars(select(Geography)).all()
    }

    counts = {"inserted": 0, "updated": 0}

    for spec in specs:
        key = (
            spec["geography_type"],
            spec["geoid"],
            spec["vintage"],
        )
        geography = geographies.get(key)

        values = {
            "name": spec["name"],
            "geography_type": spec["geography_type"],
            "geoid": spec["geoid"],
            "vintage": spec["vintage"],
            "state_fips": spec["state_fips"],
            "county_fips": spec["county_fips"],
            "latitude": spec["latitude"],
            "longitude": spec["longitude"],
        }

        if geography is None:
            geography = Geography(
                id=uuid4(),
                parent_id=None,
                **values,
                metadata_json=spec["metadata_json"],
            )
            session.add(geography)
            geographies[key] = geography
            counts["inserted"] += 1
        else:
            for field, value in values.items():
                setattr(geography, field, value)

            geography.metadata_json = {
                **(geography.metadata_json or {}),
                **spec["metadata_json"],
            }
            counts["updated"] += 1

    session.flush()

    for spec in specs:
        key = (
            spec["geography_type"],
            spec["geoid"],
            spec["vintage"],
        )
        parent_key = spec["parent_key"]

        if parent_key is None:
            geographies[key].parent_id = None
            continue

        parent = geographies.get(parent_key)

        if parent is None:
            raise CensusSourceError(f"Missing parent geography {parent_key} for {key}")

        geographies[key].parent_id = parent.id

    session.flush()
    return geographies, counts


def upsert_relationships(
    session: Session,
    geographies,
    relationship_specs,
):
    existing = {
        (
            relationship.source_geography_id,
            relationship.target_geography_id,
            relationship.relationship_type,
        ): relationship
        for relationship in session.scalars(select(GeographyRelationship)).all()
    }

    counts = {"inserted": 0, "updated": 0}

    for spec in relationship_specs:
        source = geographies.get(
            (
                "metropolitan_statistical_area",
                spec["source_geoid"],
                spec["source_vintage"],
            )
        )

        if source is None:
            source = geographies.get(
                (
                    "micropolitan_statistical_area",
                    spec["source_geoid"],
                    spec["source_vintage"],
                )
            )

        target = geographies.get(
            (
                "county",
                spec["target_geoid"],
                spec["target_vintage"],
            )
        )

        if source is None or target is None:
            raise CensusSourceError(
                "Unable to resolve CBSA/county relationship "
                f"{spec['source_geoid']}/{spec['target_geoid']} "
                f"for county vintage {spec['target_vintage']}"
            )

        key = (source.id, target.id, CONTAINS)
        relationship = existing.get(key)

        if relationship is None:
            relationship = GeographyRelationship(
                source_geography_id=source.id,
                target_geography_id=target.id,
                relationship_type=CONTAINS,
                metadata_json=spec["metadata_json"],
            )
            session.add(relationship)
            existing[key] = relationship
            counts["inserted"] += 1
        else:
            relationship.metadata_json = {
                **(relationship.metadata_json or {}),
                **spec["metadata_json"],
            }
            counts["updated"] += 1

    session.flush()
    return counts


def print_plan(
    session: Session,
    specs,
    relationship_specs,
):
    existing_geographies = {
        (item.geography_type, item.geoid, item.vintage)
        for item in session.scalars(select(Geography)).all()
    }

    new_geographies = [
        spec
        for spec in specs
        if (
            spec["geography_type"],
            spec["geoid"],
            spec["vintage"],
        )
        not in existing_geographies
    ]

    existing_relationships = {
        (
            item.source_geography_id,
            item.target_geography_id,
            item.relationship_type,
        )
        for item in session.scalars(select(GeographyRelationship)).all()
    }

    existing_ids = {
        (item.geography_type, item.geoid, item.vintage): item.id
        for item in session.scalars(select(Geography)).all()
    }

    new_relationships = 0

    for spec in relationship_specs:
        source_id = existing_ids.get(
            (
                "metropolitan_statistical_area",
                spec["source_geoid"],
                spec["source_vintage"],
            )
        ) or existing_ids.get(
            (
                "micropolitan_statistical_area",
                spec["source_geoid"],
                spec["source_vintage"],
            )
        )

        target_id = existing_ids.get(
            (
                "county",
                spec["target_geoid"],
                spec["target_vintage"],
            )
        )

        if (
            source_id is None
            or target_id is None
            or (source_id, target_id, CONTAINS) not in existing_relationships
        ):
            new_relationships += 1

    print("\nCensus geography import dry run")
    print("--------------------------------")
    print(f"Geography records validated: {len(specs):,}")
    print(f"Existing geography matches: {len(specs) - len(new_geographies):,}")
    print(f"New geography records: {len(new_geographies):,}")
    print(f"CBSA/county memberships validated: {len(relationship_specs):,}")
    print(f"New relationships (estimated): {new_relationships:,}")
    print("\nNo database records have been changed.")


def execute_import(session: Session, specs, relationship_specs):
    register_sources_and_datasets(session)

    _, geography_counts = upsert_geographies(session, specs)

    geographies = {
        (item.geography_type, item.geoid, item.vintage): item
        for item in session.scalars(select(Geography)).all()
    }

    relationship_counts = upsert_relationships(
        session,
        geographies,
        relationship_specs,
    )

    print("\nCensus geography import completed")
    print("---------------------------------")
    print(f"Geographies inserted: {geography_counts['inserted']:,}")
    print(f"Geographies updated: {geography_counts['updated']:,}")
    print(f"Relationships inserted: {relationship_counts['inserted']:,}")
    print(f"Relationships updated: {relationship_counts['updated']:,}")


def main():
    parser = argparse.ArgumentParser(
        description="Import Census TIGER and OMB geography reference data."
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Write changes to PostgreSQL. Without this flag, only perform a dry run.",
    )
    args = parser.parse_args()

    print("Reading and validating Census reference files...")
    tiger_data, omb = load_reference_data()

    for vintage, (states, counties, places) in tiger_data.items():
        print(f"\nTIGER {vintage}")
        print(f"States: {len(states):,}")
        print(f"Counties: {len(counties):,}")
        print(f"Places and CDPs: {len(places):,}")

    print(f"\nMetropolitan and micropolitan areas: {len(omb.cbsas):,}")
    print(f"CBSA/county memberships per county vintage: {len(omb.memberships):,}")

    specs = build_geography_specs(tiger_data, omb)
    relationship_specs = build_relationship_specs(omb)

    print(f"Total geography specifications: {len(specs):,}")
    print(f"Total relationship specifications: {len(relationship_specs):,}")

    session = get_session_factory()()

    try:
        if not args.execute:
            print_plan(session, specs, relationship_specs)
            return

        with session.begin():
            execute_import(session, specs, relationship_specs)
    finally:
        session.close()


if __name__ == "__main__":
    main()
