from enum import StrEnum


class GeographyType(StrEnum):
    COUNTRY = "country"
    STATE = "state"
    COUNTY = "county"
    COUNTY_SUBDIVISION = "county_subdivision"
    PLACE = "place"
    CENSUS_DESIGNATED_PLACE = "census_designated_place"
    METROPOLITAN_STATISTICAL_AREA = "metropolitan_statistical_area"
    MICROPOLITAN_STATISTICAL_AREA = "micropolitan_statistical_area"
    CENSUS_TRACT = "census_tract"
    ZIP_CODE_TABULATION_AREA = "zip_code_tabulation_area"


class GeographyRelationshipType(StrEnum):
    CONTAINS = "contains"
    OVERLAPS = "overlaps"
    ASSOCIATED_WITH = "associated_with"
