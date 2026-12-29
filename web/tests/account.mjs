import test from "node:test";
import assert from "node:assert/strict";
import { post, AccessError } from "../src/account.ts";

test("auth uses only same-origin JSON, browser-managed credentials and no redirects", async (t) => {
  const mock = t.mock.method(globalThis, "fetch", async (url, opts) => {
    assert.equal(url, "/api/v1/auth/login");
    assert.equal(opts.credentials, "same-origin");
    assert.equal(opts.mode, "same-origin");
    assert.equal(opts.referrerPolicy, "no-referrer");
    assert.equal(opts.redirect, "error");
    assert.equal(opts.cache, "no-store");
    assert.equal(opts.method, "POST");
    assert.equal(opts.headers["Content-Type"], "application/json");
    assert.equal(JSON.parse(opts.body).email, "sample@example.com");
    return Response.json({ signed_in: true });
  });
  await post("login", { email: "sample@example.com" });
  assert.equal(mock.mock.callCount(), 1);
});
test("failed requests neither echo secrets nor automatically retry", async (t) => {
  const mock = t.mock.method(globalThis, "fetch", async () =>
    Response.json({ detail: "sample-secret" }, { status: 429 }),
  );
  await assert.rejects(
    post("complete", {}),
    (e) =>
      e instanceof AccessError &&
      e.status === 429 &&
      !e.message.includes("sample-secret"),
  );
  assert.equal(mock.mock.callCount(), 1);
});
test("reject wrong response shapes, including mismatched WebAuthn stages", async (t) => {
  const mock = t.mock.method(globalThis, "fetch", async () =>
    Response.json({
      ticket: "a".repeat(64),
      stage: "create",
      options: { challenge: "stub" },
    }),
  );
  await assert.rejects(post("login"), AccessError);
  await assert.rejects(post("sessions"), AccessError);
  await assert.rejects(post("complete"), AccessError);
  await assert.rejects(post("recovery/dispute"), AccessError);
  assert.equal(mock.mock.callCount(), 4);
});

test("setup rejects expired timers and invalid QR matrices", async (t) => {
  const setup = {
    ticket: "a".repeat(64),
    key: "A".repeat(32),
    qr: Array(21).fill("0".repeat(21)),
    ttl: 600,
  };
  t.mock.method(globalThis, "fetch", async () => Response.json(setup));
  assert.deepEqual(await post("setup"), setup);
  setup.ttl = 0;
  await assert.rejects(post("setup"), AccessError);
  setup.ttl = 600;
  setup.qr[0] = "1";
  await assert.rejects(post("setup"), AccessError);
  setup.qr[0] = "x".repeat(21);
  await assert.rejects(post("setup"), AccessError);
});
test("invitation signup and replacement reject malformed responses", async (t) => {
  const mock = t.mock.method(globalThis, "fetch", async () =>
    Response.json({ requested: true }),
  );
  await post("employee");
  await assert.rejects(post("codes/replace"), AccessError);
  mock.mock.mockImplementation(async () =>
    Response.json({ backups: Array(10).fill("not-a-code") }),
  );
  await assert.rejects(post("codes/replace"), AccessError);
  mock.mock.mockImplementation(async () =>
    Response.json({ event: "passkey_added", devices: [{}] }),
  );
  await assert.rejects(post("keys/finish"), AccessError);
});
