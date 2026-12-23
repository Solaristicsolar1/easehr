import test from "node:test";
import assert from "node:assert/strict";
import { simulate } from "../src/geofence.ts";

const center = { latitude: 0, longitude: 0 };
const a = {
  ...center,
  code: "A",
  name: "Office",
  radius: null,
  accuracy: null,
};
const defaults = { enabled: true, radius: 100, accuracy: 30 };
const config = { defaults, sites: [a] };
test("Company defaults and per-site overrides", () => {
  assert.match(simulate(config, center, 20), /^Inside/);
  assert.match(
    simulate(
      { ...config, defaults: { ...defaults, enabled: false } },
      center,
      20,
    ),
    /off/,
  );
  assert.match(
    simulate({ ...config, sites: [{ ...a, accuracy: 5 }] }, center, 20),
    /Poor accuracy/,
  );
  const p = { latitude: 0.002, longitude: 0 };
  assert.match(simulate(config, p, 10), /^Outside/);
  assert.match(
    simulate({ ...config, sites: [{ ...a, radius: 300 }] }, p, 10),
    /^Inside/,
  );
});
test("Ambiguous and invalid readings never choose a site", () => {
  assert.match(
    simulate(config, { ...center, latitude: 0.0009 }, 10),
    /Too close/,
  );
  assert.match(
    simulate({ ...config, sites: [a, { ...a, code: "B" }] }, center, 5),
    /More than one/,
  );
  for (const error of [0, -1, NaN, Infinity, 31])
    assert.match(simulate(config, center, error), /^Review/);
  assert.match(simulate(config, { ...center, latitude: 91 }, 2), /^Review/);
  assert.match(simulate({ ...config, sites: [] }, center, 2), /No current/);
});
test("Nearby sites across the international date line", () => {
  assert.match(
    simulate(
      { ...config, sites: [{ ...a, longitude: 179.9999 }] },
      { ...center, longitude: -179.9999 },
      5,
    ),
    /^Inside/,
  );
});
test("An outside result needs sufficient accuracy for every excluded site", () => {
  const sites = [a, { ...a, code: "B", longitude: 1, accuracy: 5 }];
  assert.match(
    simulate({ defaults, sites }, { latitude: 2, longitude: 0 }, 10),
    /^Review/,
  );
  assert.match(
    simulate({ defaults, sites }, { latitude: 2, longitude: 0 }, 3),
    /^Outside/,
  );
});
