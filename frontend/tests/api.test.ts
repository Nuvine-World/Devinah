import test from "node:test";
import assert from "node:assert/strict";
import { fetchReadiness, parseReadiness } from "../src/lib/api.ts";

const report = {
  status: "not_ready",
  dependencies: {
    database: { status: "unavailable", detail: "Start PostgreSQL." },
    ollama: { status: "missing_model", detail: "Download the configured model." },
  },
};

test("a 503 response preserves actionable dependency details", async (t) => {
  t.mock.method(globalThis, "fetch", async () => new Response(JSON.stringify(report), { status: 503 }));
  assert.deepEqual(await fetchReadiness(), report);
});

test("unexpected server failures do not masquerade as readiness", async (t) => {
  t.mock.method(globalThis, "fetch", async () => new Response("Proxy failed", { status: 502 }));
  await assert.rejects(fetchReadiness(), /could not complete/);
});

test("malformed responses are rejected", () => {
  for (const value of [null, {}, { status: "ready", dependencies: {} }, { ...report, status: "unknown" }]) {
    assert.throws(() => parseReadiness(value), /Unexpected/);
  }
});

test("request cancellation is passed to fetch", async (t) => {
  const controller = new AbortController();
  controller.abort();
  t.mock.method(globalThis, "fetch", async (_url, options) => {
    assert.equal(options.signal, controller.signal);
    options.signal.throwIfAborted();
  });
  await assert.rejects(fetchReadiness(controller.signal), { name: "AbortError" });
});

test("a healthy API response returns both ready dependencies", async (t) => {
  const ready = {
    status: "ready",
    dependencies: {
      database: { status: "ready", detail: "Database ready." },
      ollama: { status: "ready", detail: "Model available." },
    },
  };
  t.mock.method(globalThis, "fetch", async () => new Response(JSON.stringify(ready)));
  assert.deepEqual(await fetchReadiness(), ready);
});
