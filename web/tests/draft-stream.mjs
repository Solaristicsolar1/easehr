import test from "node:test";
import assert from "node:assert/strict";
import { readRun } from "../src/draft-stream.ts";

function stream(text) {
  const bytes = new TextEncoder().encode(text);
  return new Response(
    new ReadableStream({
      start(controller) {
        for (const byte of bytes) controller.enqueue(Uint8Array.of(byte));
        controller.close();
      },
    }),
    { headers: { "Content-Type": "application/x-ndjson" } },
  );
}
const steps = ["draft", "validate", "review", "access"].map(
  (stage, ms) => JSON.stringify({ stage, ms }) + "\n",
);
test("live vacancy events survive split UTF-8 and report server times", async () => {
  const updates = [];
  const result = await readRun(
    stream(
      steps.join("") +
        JSON.stringify({
          status: 200,
          ms: 10,
          draft: { title: "Développeur" },
        }) +
        "\n",
    ),
    (times) => updates.push(times),
  );
  assert.equal(result.draft.title, "Développeur");
  assert.deepEqual(updates, [
    [0],
    [0, 1],
    [0, 1, 2],
    [0, 1, 2, 3],
    [0, 1, 2, 3, 10],
  ]);
});
test("stopped runs suppress previews and incomplete streams fail closed", async () => {
  const end = (status) =>
    JSON.stringify({ status, ms: 5, draft: { title: "Hidden" } }) + "\n";
  const response = await readRun(stream(steps.join("") + end(403)), () => {});
  assert.equal(response.status, 403);
  assert.equal(response.draft, undefined);
  for (const text of [
    steps[1],
    steps[0] + end(200),
    steps.join(""),
    steps[0] + steps[0],
  ]) {
    await assert.rejects(readRun(stream(text), () => {}));
  }
});
