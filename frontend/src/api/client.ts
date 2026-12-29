import type {
  BenchmarkResponse,
  ExtractionResponse,
  QuarantineItem,
  TraceEvent,
} from "../types/api";

function makeRequestId(): string {
  return crypto.randomUUID ? crypto.randomUUID() : `req-${Date.now()}`;
}

async function handleJson<T>(res: Response): Promise<T> {
  const data = await res.json();
  if (!res.ok) {
    const detail = data?.detail;
    const msg =
      typeof detail === "object" && detail?.message
        ? `${detail.error}: ${detail.message} (run_id=${detail.run_id ?? "n/a"})`
        : JSON.stringify(detail ?? data);
    const err = new Error(msg) as Error & { runId?: string };
    if (typeof detail === "object" && detail?.run_id) {
      err.runId = detail.run_id;
    }
    throw err;
  }
  return data as T;
}

export async function fetchSchema(): Promise<Record<string, unknown>> {
  const res = await fetch("/api/schema");
  return handleJson(res);
}

export async function runExtraction(
  text: string,
  mode: "mock" | "live",
  task: string
): Promise<ExtractionResponse> {
  const res = await fetch("/api/extractions", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Request-ID": makeRequestId(),
    },
    body: JSON.stringify({ text, mode, task }),
  });
  return handleJson(res);
}

export async function fetchTrace(runId: string): Promise<TraceEvent[]> {
  const res = await fetch(`/api/runs/${runId}/trace`);
  return handleJson(res);
}

export async function runFuzzBenchmark(seed = 42): Promise<BenchmarkResponse> {
  const res = await fetch("/api/benchmarks/fuzz", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ seed, sample_count: 100 }),
  });
  return handleJson(res);
}

export async function fetchQuarantine(): Promise<QuarantineItem[]> {
  const res = await fetch("/api/quarantine");
  return handleJson(res);
}
