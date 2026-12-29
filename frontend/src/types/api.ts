export interface Ticket {
  title: string;
  severity: number;
  tags: string[];
}

export interface AttemptSummary {
  attempt_number: number;
  provider: string;
  model: string;
  outcome: string;
  validation_error_summary?: string | null;
  retry_reason?: string | null;
  duration_ms: number;
}

export interface ExtractionResponse {
  run_id: string;
  request_id: string;
  mode: "mock" | "live";
  status: "succeeded";
  result: Ticket;
  attempt_count: number;
  hop_count: number;
  latency_ms: number;
  attempts: AttemptSummary[];
}

export interface TraceEvent {
  timestamp: string;
  event_name: string;
  metadata: Record<string, unknown>;
}

export interface BenchmarkResponse {
  benchmark_id: string;
  seed: number;
  sample_count: number;
  baseline_successes: number;
  repaired_successes: number;
  baseline_rate: number;
  repaired_rate: number;
  duration_ms: number;
  methodology: string;
  created_at: string;
}

export interface QuarantineItem {
  id: number;
  run_id: string;
  reason: string;
  status: string;
  redacted_preview: string;
  created_at: string;
}
