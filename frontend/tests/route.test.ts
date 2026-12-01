import test from "node:test";
import assert from "node:assert/strict";
import { formatRoute, parseRoute } from "../src/lib/route.ts";

const ID = "a".repeat(64);

test("the waitlist confirmation has a refreshable route", () => {
  assert.deepEqual(parseRoute("#/waitlist"), { view: "waitlist" });
  assert.equal(formatRoute({ view: "waitlist" }), "#/waitlist");
});

test("library routes keep the query, sort and topic", () => {
  const route = parseRoute("#/library?q=lidar%20calibration&sort=author&topic=3");
  assert.deepEqual(route, { view: "library", q: "lidar calibration", sort: "author", topic: 3 });
  assert.deepEqual(parseRoute(formatRoute(route)), route);
  assert.equal(formatRoute({ view: "library", q: "", sort: "relevance", topic: null }), "#/library");
});

test("unknown or malformed routes fall back safely", () => {
  assert.equal(parseRoute("").view, "library");
  assert.equal(parseRoute("#/nowhere").view, "library");
  assert.equal(parseRoute("#/library?sort=drop-tables").view === "library" && (parseRoute("#/library?sort=drop-tables") as { sort: string }).sort, "relevance");
  assert.equal(parseRoute("#/paper/not-an-id/ask").view, "library");
});

test("paper routes carry the tab and page", () => {
  const route = parseRoute(`#/paper/${ID}/audit?page=5`);
  assert.deepEqual(route, { view: "paper", id: ID, tab: "audit", page: 5 });
  assert.equal(formatRoute(route), `#/paper/${ID}/audit?page=5`);
  assert.deepEqual(parseRoute(`#/paper/${ID}/bogus?page=-2`), { view: "paper", id: ID, tab: "ask", page: 1 });
});

test("compare keeps at most four valid ids", () => {
  const ids = ["b", "c", "d", "e", "f"].map((letter) => letter.repeat(64));
  const route = parseRoute(`#/compare?ids=${ids.join(",")},junk`);
  assert.deepEqual(route, { view: "compare", ids: ids.slice(0, 4) });
});
