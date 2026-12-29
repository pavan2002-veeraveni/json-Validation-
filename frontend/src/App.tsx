import { useEffect, useState } from "react";
import {
  fetchQuarantine,
  fetchSchema,
  fetchTrace,
  runExtraction,
  runFuzzBenchmark,
} from "./api/client";
import type {
  BenchmarkResponse,
  ExtractionResponse,
  QuarantineItem,
  TraceEvent,
} from "./types/api";

export function App() {
  const [text, setText] = useState("Checkout fails with HTTP 502 on mobile Safari during payment.");
  const [mode, setMode] = useState<"mock" | "live">("mock");
  const [task, setTask] = useState("repair_success");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ExtractionResponse | null>(null);
  const [traces, setTraces] = useState<TraceEvent[]>([]);
  const [benchmark, setBenchmark] = useState<BenchmarkResponse | null>(null);
  const [quarantine, setQuarantine] = useState<QuarantineItem[]>([]);
  const [schema, setSchema] = useState<Record<string, unknown> | null>(null);

  useEffect(() => {
    fetchSchema().then(setSchema).catch(() => {});
    fetchQuarantine().then(setQuarantine).catch(() => {});
  }, []);

  async function onExtract() {
    setLoading(true);
    setError(null);
    setResult(null);
    setTraces([]);
    try {
      const res = await runExtraction(text, mode, task);
      setResult(res);
      const t = await fetchTrace(res.run_id);
      setTraces(t);
    } catch (e: unknown) {
      const err = e as Error & { runId?: string };
      setError(err.message);
      if (err.runId) {
        fetchTrace(err.runId).then(setTraces).catch(() => {});
      }
      fetchQuarantine().then(setQuarantine).catch(() => {});
    } finally {
      setLoading(false);
    }
  }

  async function onBenchmark() {
    setLoading(true);
    setError(null);
    try {
      const b = await runFuzzBenchmark(42);
      setBenchmark(b);
      fetchQuarantine().then(setQuarantine).catch(() => {});
    } catch (e: unknown) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="container">
      <h1>Topic 9 — JSON Output Assessment Dashboard</h1>
      <p>Schema-first Pydantic validation, strict JSON Schema output, bounded repair loop, and 100-input fuzz benchmark.</p>

      <div className="card">
        <h2>1. Run Extraction & Repair</h2>
        <div className="row" style={{ marginBottom: 10 }}>
          <label>
            Mode:{" "}
            <select value={mode} onChange={(e) => setMode(e.target.value as "mock" | "live")}>
              <option value="mock">Mock (Deterministic)</option>
              <option value="live">Live (OpenAI Strict JSON)</option>
            </select>
          </label>
          <label>
            Scenario:{" "}
            <select value={task} onChange={(e) => setTask(e.target.value)} disabled={mode === "live"}>
              <option value="happy">Happy Path</option>
              <option value="repair_success">Repair Success (3 attempts)</option>
              <option value="coercion_reject">Coercion Rejection ("5" vs 5)</option>
              <option value="exhausted">Exhausted & Quarantine</option>
              <option value="timeout">Timeout Failure</option>
              <option value="transient_retry">Transient Backoff Recovery</option>
            </select>
          </label>
        </div>
        <textarea
          rows={3}
          style={{ width: "100%", marginBottom: 10 }}
          value={text}
          onChange={(e) => setText(e.target.value)}
          aria-label="Extraction input text"
        />
        <div className="row">
          <button onClick={onExtract} disabled={loading}>Run Extraction</button>
          <button onClick={onBenchmark} disabled={loading}>Run 100-Input Fuzz Benchmark</button>
        </div>
      </div>

      {error && (
        <div className="card error" role="alert">
          <strong>Failure (Fail-Closed — No Unvalidated Output Returned):</strong> {error}
        </div>
      )}

      {result && (
        <div className="card">
          <h2>Validated Result <span className="badge">{result.mode}</span> <span className="badge">{result.latency_ms} ms</span></h2>
          <pre>{JSON.stringify(result.result, null, 2)}</pre>
          <h3>Attempts ({result.attempt_count} attempts / {result.hop_count} hops)</h3>
          <pre>{JSON.stringify(result.attempts, null, 2)}</pre>
        </div>
      )}

      {traces.length > 0 && (
        <div className="card">
          <h2>Structured Trace Events</h2>
          <pre>{JSON.stringify(traces, null, 2)}</pre>
        </div>
      )}

      {benchmark && (
        <div className="card">
          <h2>100-Input Fuzz Benchmark (Seed {benchmark.seed})</h2>
          <p>
            <strong>Baseline:</strong> {benchmark.baseline_successes}/{benchmark.sample_count} ({(benchmark.baseline_rate * 100).toFixed(1)}%) |{" "}
            <strong>Repaired:</strong> {benchmark.repaired_successes}/{benchmark.sample_count} ({(benchmark.repaired_rate * 100).toFixed(1)}%) |{" "}
            <strong>Duration:</strong> {benchmark.duration_ms} ms
          </p>
          <p style={{ fontSize: 13, opacity: 0.85 }}>{benchmark.methodology}</p>
        </div>
      )}

      <div className="card">
        <h2>Quarantined Failures ({quarantine.length})</h2>
        <pre>{JSON.stringify(quarantine.slice(0, 10), null, 2)}</pre>
      </div>

      {schema && (
        <div className="card">
          <h2>Derived Strict JSON Schema (from Pydantic Ticket)</h2>
          <pre>{JSON.stringify(schema, null, 2)}</pre>
        </div>
      )}
    </div>
  );
}

export default App;
