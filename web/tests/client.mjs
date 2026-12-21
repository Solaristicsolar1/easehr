import test from "node:test";
import assert from "node:assert/strict";
import { verify, healthy, ApiError } from "../src/api.ts";
test("only sends same-origin JSON, never puts secrets into paths", async (t) => {
  for (const action of ["request", "resend", "confirm"]) {
    const value = action === "confirm" ? "a".repeat(64) : "ada@example.com";
    const mock = t.mock.method(globalThis, "fetch", async (url, o) => {
      assert.equal(url, "/api/v1/auth/email-verification/" + action);
      assert.equal(o.redirect, "error");
      assert.equal(o.credentials, "omit");
      assert.equal(o.mode, "same-origin");
      assert.deepEqual(
        JSON.parse(o.body),
        action === "confirm" ? { token: value } : { email: value },
      );
      return Response.json(
        { message: "ok" },
        { status: action === "confirm" ? 200 : 202 },
      );
    });
    await verify(action, value);
    assert.equal(mock.mock.callCount(), 1);
    mock.mock.restore();
  }
});
test("reject bad links without making a request", async (t) => {
  const mock = t.mock.method(globalThis, "fetch", () => assert.fail());
  await assert.rejects(verify("confirm", "bad"), ApiError);
  assert.equal(mock.mock.callCount(), 0);
});
test("respect retry delay and discard error details", async (t) => {
  t.mock.method(globalThis, "fetch", async () =>
    Response.json(
      { detail: "private" },
      { status: 429, headers: { "Retry-After": "82" } },
    ),
  );
  await assert.rejects(
    verify("request", "ada@example.com"),
    (e) => e.retryAfter === 82 && !e.message.includes("private"),
  );
});
test("reject unexpected responses and unhealthy services", async (t) => {
  t.mock.method(globalThis, "fetch", async () =>
    Response.json({}, { status: 202 }),
  );
  assert.equal(await healthy(), false);
  await assert.rejects(verify("resend", "ada@example.com"), ApiError);
});
test("timeout does not repeat a submission", async (t) => {
  t.mock.method(AbortSignal, "timeout", (ms) => {
    assert.equal(ms, 10000);
    return AbortSignal.abort(new Error("deadline"));
  });
  const mock = t.mock.method(globalThis, "fetch", async (_, o) =>
    o.signal.throwIfAborted(),
  );
  await assert.rejects(verify("request", "ada@example.com"), /deadline/);
  assert.equal(mock.mock.callCount(), 1);
});
test("health check", async (t) => {
  t.mock.method(globalThis, "fetch", async (url) => {
    assert.equal(url, "/health");
    return Response.json({ status: "healthy" });
  });
  assert.ok(await healthy());
});
