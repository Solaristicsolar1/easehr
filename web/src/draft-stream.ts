export const stages = ["draft", "validate", "review", "access"] as const;

// Times are relative to this request. No generated content enters the timeline.
export async function readRun(
  response: Response,
  progress: (times: number[]) => void,
) {
  if (
    !response.body ||
    response.headers.get("content-type")?.split(";")[0] !==
      "application/x-ndjson"
  )
    throw new Error();
  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let pending = "",
    bytes = 0;
  const times: number[] = [];
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) throw new Error();
      bytes += value.byteLength;
      if (bytes > 98304) throw new Error();
      pending += decoder.decode(value, { stream: true });
      let end;
      while ((end = pending.indexOf("\n")) >= 0) {
        const row = JSON.parse(pending.slice(0, end));
        pending = pending.slice(end + 1);
        if (!Number.isSafeInteger(row.ms) || row.ms < (times.at(-1) ?? 0))
          throw new Error();
        if ("status" in row) {
          if (
            ![200, 401, 403, 500, 502].includes(row.status) ||
            (row.status === 200 && times.length !== stages.length)
          )
            throw new Error();
          progress([...times, row.ms]);
          return {
            status: row.status as number,
            draft: row.status === 200 ? row.draft : undefined,
          };
        }
        if (times.length >= stages.length || row.stage !== stages[times.length])
          throw new Error();
        times.push(row.ms);
        progress([...times]);
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
  }
}
