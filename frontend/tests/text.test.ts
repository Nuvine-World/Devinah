import test from "node:test";
import assert from "node:assert/strict";
import { ApiError, api, describeError } from "../src/lib/http.ts";
import { checklistMarkdown, flashcardsCsv, highlight } from "../src/lib/text.ts";
import type { ChecklistItem } from "../src/types/api.ts";

test("highlight marks word prefixes without regex injection", () => {
  assert.deepEqual(highlight("Lidar calibration of lidars", ["lidar"]), [
    { text: "Lidar", hit: true },
    { text: " calibration of ", hit: false },
    { text: "lidars", hit: true },
  ]);
  assert.deepEqual(highlight("a (b) c", ["(b"]), [{ text: "a (b) c", hit: false }]);
  assert.deepEqual(highlight("plain", []), [{ text: "plain", hit: false }]);
});

test("checklist export separates reported values from assumptions", () => {
  const items: ChecklistItem[] = [
    { id: "1", category: "Hyperparameters", label: "Learning rate", value: "0.0002", source: "reported", status: "verified", page: 5, done: true, note: "" },
    { id: "2", category: "Hyperparameters", label: "Weight decay", value: "1e-2", source: "suggested", status: "not_found", page: null, done: false, note: "Not reported." },
  ];
  const markdown = checklistMarkdown("PointPillars", items);
  assert.match(markdown, /- \[x\] \*\*Learning rate\*\*: 0\.0002 _\(Reported by authors, p\. 5\)_/);
  assert.match(markdown, /- \[ \] \*\*Weight decay\*\*: 1e-2 _\(Suggested default \(assumption\)\)_/);
  assert.match(markdown, / {2}- Not reported\./);
});

test("flashcard CSV quotes commas, quotes and newlines", () => {
  const csv = flashcardsCsv([{ front: 'What is "BEV", exactly?', back: "Bird's eye\nview", page: 2, quote: null, kind: "abbreviation" }]);
  assert.equal(csv, 'Front,Back,Page\n"What is ""BEV"", exactly?","Bird\'s eye\nview",2');
});

test("API errors surface the server's detail", async (t) => {
  t.mock.method(globalThis, "fetch", async () => new Response(JSON.stringify({ detail: "Paper not found." }), { status: 404 }));
  await assert.rejects(api("/api/papers/x"), (error: unknown) => error instanceof ApiError && error.status === 404 && error.message === "Paper not found.");
  assert.equal(describeError(422, { detail: [{ loc: ["body", "password"], msg: "too short" }] }), "password: too short");
  assert.match(describeError(500, null), /server could not complete/);
});

test("JSON bodies are sent with a content type", async (t) => {
  const calls: RequestInit[] = [];
  t.mock.method(globalThis, "fetch", async (_url: string, init: RequestInit) => {
    calls.push(init);
    return new Response(JSON.stringify({ ok: true }));
  });
  assert.deepEqual(await api("/api/x", { method: "POST", json: { a: 1 } }), { ok: true });
  assert.equal((calls[0].headers as Record<string, string>)["Content-Type"], "application/json");
  assert.equal(calls[0].body, '{"a":1}');
  assert.equal(calls[0].credentials, "same-origin");
});
