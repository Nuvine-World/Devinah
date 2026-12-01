export const PAPER_TABS = [
  "ask", "summary", "explain", "flashcards", "audit", "checklist", "structure", "related",
] as const;
export type PaperTab = (typeof PAPER_TABS)[number];

export type Route =
  | { view: "library"; q: string; sort: string; topic: number | null }
  | { view: "paper"; id: string; tab: PaperTab; page: number }
  | { view: "compare"; ids: string[] }
  | { view: "topics" }
  | { view: "settings" }
  | { view: "waitlist" };

export const SORTS = ["relevance", "matched", "author", "year", "title", "keyword"] as const;

function integer(value: string | null, fallback: number | null): number | null {
  if (value === null || !/^\d+$/.test(value)) return fallback;
  return Number(value);
}

export function parseRoute(hash: string): Route {
  const [path, search = ""] = hash.replace(/^#/, "").split("?");
  const params = new URLSearchParams(search);
  const parts = path.split("/").filter(Boolean).map(decodeURIComponent);
  switch (parts[0]) {
    case "paper": {
      if (!parts[1] || !/^[0-9a-f]{64}$/.test(parts[1])) break;
      const tab = (PAPER_TABS as readonly string[]).includes(parts[2] ?? "") ? (parts[2] as PaperTab) : "ask";
      return { view: "paper", id: parts[1], tab, page: Math.max(1, integer(params.get("page"), 1) ?? 1) };
    }
    case "compare":
      return {
        view: "compare",
        ids: (params.get("ids") ?? "").split(",").filter((id) => /^[0-9a-f]{64}$/.test(id)).slice(0, 4),
      };
    case "topics":
      return { view: "topics" };
    case "settings":
      return { view: "settings" };
    case "waitlist":
      return { view: "waitlist" };
  }
  const sort = params.get("sort") ?? "relevance";
  return {
    view: "library",
    q: params.get("q") ?? "",
    sort: (SORTS as readonly string[]).includes(sort) ? sort : "relevance",
    topic: integer(params.get("topic"), null),
  };
}

export function formatRoute(route: Route): string {
  switch (route.view) {
    case "paper": {
      const page = route.page > 1 ? `?page=${route.page}` : "";
      return `#/paper/${route.id}/${route.tab}${page}`;
    }
    case "compare":
      return route.ids.length ? `#/compare?ids=${route.ids.join(",")}` : "#/compare";
    case "topics":
      return "#/topics";
    case "settings":
      return "#/settings";
    case "waitlist":
      return "#/waitlist";
    case "library": {
      const params = new URLSearchParams();
      if (route.q) params.set("q", route.q);
      if (route.sort !== "relevance") params.set("sort", route.sort);
      if (route.topic !== null) params.set("topic", String(route.topic));
      const query = params.toString();
      return query ? `#/library?${query}` : "#/library";
    }
  }
}

export function navigate(route: Route): void {
  const target = formatRoute(route);
  if (globalThis.location && globalThis.location.hash !== target) globalThis.location.hash = target;
}
