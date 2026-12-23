export type Point = { latitude: number; longitude: number };
export type Boundary = Point & {
  code: string;
  name: string;
  radius: number | null;
  accuracy: number | null;
};
export type Defaults = { enabled: boolean; radius: number; accuracy: number };
export type Settings = {
  version: number;
  defaults: Defaults;
  sites: Boundary[];
  selected: { code: string; name: string; version: number } | null;
};

function distance(a: Point, b: Point) {
  const rad = Math.PI / 180;
  const h =
    Math.sin(((a.latitude - b.latitude) * rad) / 2) ** 2 +
    Math.cos(a.latitude * rad) *
      Math.cos(b.latitude * rad) *
      Math.sin(((a.longitude - b.longitude) * rad) / 2) ** 2;
  return 12742000 * Math.asin(Math.sqrt(Math.min(1, h)));
}

export function simulate(
  { defaults, sites }: Settings,
  point: Point,
  error: number,
) {
  if (!defaults.enabled) return "Geofencing is off.";
  if (!sites.length) return "No current boundaries.";
  if (
    !Number.isFinite(error) ||
    error <= 0 ||
    !(Math.abs(point.latitude) <= 90 && Math.abs(point.longitude) <= 180)
  )
    return "Review · Invalid reading.";
  const possible = sites
    .map((site) => ({
      site,
      d: distance(point, site),
      radius: site.radius ?? defaults.radius,
      limit: site.accuracy ?? defaults.accuracy,
    }))
    .filter((x) => x.d - error <= x.radius);
  if (possible.length > 1) return "Review · More than one site is possible.";
  if (!possible.length)
    return sites.some((s) => error > (s.accuracy ?? defaults.accuracy))
      ? "Review · Poor accuracy."
      : "Outside all boundaries.";
  const { site, d, radius, limit } = possible[0];
  if (error > limit) return "Review · Poor accuracy.";
  if (d + error >= radius) return "Review · Too close to the boundary.";
  return "Inside · " + site.name + " (" + site.code + ")";
}
