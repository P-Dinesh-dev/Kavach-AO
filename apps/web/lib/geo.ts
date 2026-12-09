// Approximate centroids for every Indian state and union territory (28 + 8).
// Used only to place circles on the map. Not survey-accurate.

export interface Centroid {
  name: string;
  lat: number;
  lon: number;
}

export const INDIA_CENTRE: [number, number] = [78.9, 22.6];

export const CENTROIDS: Centroid[] = [
  { name: "Andhra Pradesh", lat: 15.9, lon: 79.7 },
  { name: "Arunachal Pradesh", lat: 28.2, lon: 94.7 },
  { name: "Assam", lat: 26.2, lon: 92.9 },
  { name: "Bihar", lat: 25.6, lon: 85.6 },
  { name: "Chhattisgarh", lat: 21.3, lon: 81.7 },
  { name: "Goa", lat: 15.3, lon: 74.0 },
  { name: "Gujarat", lat: 22.3, lon: 71.2 },
  { name: "Haryana", lat: 29.1, lon: 76.1 },
  { name: "Himachal Pradesh", lat: 31.8, lon: 77.2 },
  { name: "Jharkhand", lat: 23.6, lon: 85.3 },
  { name: "Karnataka", lat: 15.3, lon: 75.7 },
  { name: "Kerala", lat: 10.5, lon: 76.3 },
  { name: "Madhya Pradesh", lat: 23.5, lon: 78.7 },
  { name: "Maharashtra", lat: 19.7, lon: 75.7 },
  { name: "Manipur", lat: 24.7, lon: 93.9 },
  { name: "Meghalaya", lat: 25.5, lon: 91.4 },
  { name: "Mizoram", lat: 23.2, lon: 92.9 },
  { name: "Nagaland", lat: 26.2, lon: 94.6 },
  { name: "Odisha", lat: 20.9, lon: 84.8 },
  { name: "Punjab", lat: 31.1, lon: 75.3 },
  { name: "Rajasthan", lat: 26.4, lon: 73.8 },
  { name: "Sikkim", lat: 27.5, lon: 88.5 },
  { name: "Tamil Nadu", lat: 11.1, lon: 78.7 },
  { name: "Telangana", lat: 18.1, lon: 79.0 },
  { name: "Tripura", lat: 23.9, lon: 91.9 },
  { name: "Uttar Pradesh", lat: 26.8, lon: 80.9 },
  { name: "Uttarakhand", lat: 30.1, lon: 79.2 },
  { name: "West Bengal", lat: 22.9, lon: 87.8 },
  { name: "Andaman and Nicobar Islands", lat: 11.7, lon: 92.7 },
  { name: "Chandigarh", lat: 30.7, lon: 76.8 },
  { name: "Dadra and Nagar Haveli and Daman and Diu", lat: 20.4, lon: 72.9 },
  { name: "Delhi", lat: 28.6, lon: 77.2 },
  { name: "Jammu and Kashmir", lat: 33.8, lon: 76.6 },
  { name: "Ladakh", lat: 34.2, lon: 77.6 },
  { name: "Lakshadweep", lat: 10.6, lon: 72.6 },
  { name: "Puducherry", lat: 11.9, lon: 79.8 },
];

// Alternative spellings the API may send, mapped to a canonical name above.
const ALIASES: Record<string, string> = {
  orissa: "Odisha",
  pondicherry: "Puducherry",
  uttaranchal: "Uttarakhand",
  "nct of delhi": "Delhi",
  "national capital territory of delhi": "Delhi",
  "andaman and nicobar": "Andaman and Nicobar Islands",
  "andaman nicobar islands": "Andaman and Nicobar Islands",
  "dadra and nagar haveli": "Dadra and Nagar Haveli and Daman and Diu",
  "daman and diu": "Dadra and Nagar Haveli and Daman and Diu",
  "dadra nagar haveli and daman diu": "Dadra and Nagar Haveli and Daman and Diu",
  "jammu kashmir": "Jammu and Kashmir",
  "ladakh ut": "Ladakh",
};

/** Lower-case, "&" becomes "and", punctuation removed, whitespace collapsed. */
export function normaliseState(name: string): string {
  return name
    .toLowerCase()
    .replace(/&/g, " and ")
    .replace(/[^a-z ]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

const BY_KEY = new Map<string, Centroid>();
for (const c of CENTROIDS) BY_KEY.set(normaliseState(c.name), c);
for (const [alias, canonical] of Object.entries(ALIASES)) {
  const target = CENTROIDS.find((c) => c.name === canonical);
  if (target) BY_KEY.set(normaliseState(alias), target);
}

/** Returns the centroid for a state name from the API, or null if it is not recognised. */
export function centroidFor(state: string | null | undefined): Centroid | null {
  if (!state) return null;
  return BY_KEY.get(normaliseState(state)) ?? null;
}

export interface MapPoint {
  state: string | null;
  scanned: number;
  compromised: number;
}

export interface MapFeature {
  type: "Feature";
  geometry: { type: "Point"; coordinates: [number, number] };
  properties: { name: string; scanned: number; compromised: number; rate: number; radius: number };
}

/**
 * Turns per-state counts into GeoJSON points at state centroids. Several API names can resolve
 * to the same centroid (for example the two halves of Dadra and Nagar Haveli and Daman and Diu),
 * so counts are merged per canonical name. Unrecognised states are left out of the map.
 */
export function mapFeatures(points: MapPoint[]): { type: "FeatureCollection"; features: MapFeature[] } {
  const merged = new Map<string, { scanned: number; compromised: number; c: Centroid }>();
  for (const p of points) {
    const c = centroidFor(p.state);
    if (!c) continue;
    const cur = merged.get(c.name) ?? { scanned: 0, compromised: 0, c };
    cur.scanned += p.scanned;
    cur.compromised += p.compromised;
    merged.set(c.name, cur);
  }
  const features: MapFeature[] = [...merged.values()].map(({ scanned, compromised, c }) => ({
    type: "Feature",
    geometry: { type: "Point", coordinates: [c.lon, c.lat] },
    properties: {
      name: c.name,
      scanned,
      compromised,
      rate: scanned > 0 ? compromised / scanned : 0,
      // Circle area grows with the square root of pages scanned, clamped so small states stay visible.
      radius: Math.min(36, Math.max(5, 4 + Math.sqrt(scanned) * 1.2)),
    },
  }));
  return { type: "FeatureCollection", features };
}
