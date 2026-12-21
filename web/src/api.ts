type Operation = "request" | "resend" | "confirm";
export class ApiError extends Error {
  retryAfter: number;
  constructor(status: number, retry = 0) {
    super(
      status === 429
        ? "Too many attempts. Please wait before trying again."
        : status === 422
          ? "Check the email address and try again."
          : status === 400
            ? "This link may have expired. Request a new link."
            : "We couldn’t confirm the result. Check your connection and try again.",
    );
    this.retryAfter = retry;
  }
}
async function call(path: string, expected: number, payload?: object) {
  const response = await fetch(path, {
    method: payload ? "POST" : "GET",
    body: payload && JSON.stringify(payload),
    headers: payload ? { "Content-Type": "application/json" } : {},
    mode: "same-origin",
    credentials: "omit",
    redirect: "error",
    cache: "no-store",
    referrerPolicy: "no-referrer",
    signal: AbortSignal.timeout(10000),
  });
  if (response.status !== expected) {
    const delay = Number(response.headers.get("Retry-After"));
    throw new ApiError(
      response.status,
      response.status === 429 && Number.isSafeInteger(delay) && delay > 0
        ? delay
        : response.status === 429
          ? 60
          : 0,
    );
  }
  return (await response.json()) as unknown;
}
export async function healthy(): Promise<boolean> {
  try {
    const result = await call("/health", 200);
    return (
      !!result &&
      typeof result === "object" &&
      "status" in result &&
      result.status === "healthy"
    );
  } catch {
    return false;
  }
}
export async function verify(action: Operation, value: string) {
  const confirm = action === "confirm";
  if (confirm && !/^[0-9a-f]{64}$/.test(value)) throw new ApiError(400);
  const data = await call(
    "/api/v1/auth/email-verification/" + action,
    confirm ? 200 : 202,
    confirm ? { token: value } : { email: value.trim() },
  );
  if (
    !data ||
    typeof data !== "object" ||
    !("message" in data) ||
    typeof data.message !== "string" ||
    !data.message.trim()
  )
    throw new ApiError(503);
}
