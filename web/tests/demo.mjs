import test from "node:test";
import assert from "node:assert/strict";
import { available, validate, initial, people } from "../src/demo.ts";
test("only approved leave reduces availability, counting each person once", () => {
  assert.equal(available([initial[0], initial[4]], 21), people.length);
  assert.equal(available([initial[1], initial[1]], 19), people.length - 1);
  assert.equal(available(initial, 19), 8);
});
test("reject reversed dates, invalid days and overlaps including endpoints", () => {
  const r = { person: 0, start: 23, end: 24, status: "Pending" };
  assert.ok(validate(initial, r));
  assert.ok(validate(initial, { ...r, start: 25 }));
  assert.ok(validate(initial, { ...r, end: 31 }));
  assert.equal(validate(initial, { ...r, start: 24 }), "");
  assert.equal(validate(initial, { ...initial[4], status: "Pending" }), "");
});
