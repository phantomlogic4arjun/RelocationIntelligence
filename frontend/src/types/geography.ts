export type Geography = {
  id: string;
  name: string;
  geography_type: string;
  geoid?: string | null;
  vintage?: string | null;
  state_fips?: string | null;
  county_fips?: string | null;
  latitude?: number | null;
  longitude?: number | null;
  metadata_json?: Record<string, unknown>;
};

export type GeographyResponse = Geography[] | {
  items?: Geography[];
  geographies?: Geography[];
  results?: Geography[];
  total?: number;
  count?: number;
};