import type { DependencyStatus, Readiness } from "../types/health.ts";

function isDependency(value: unknown): value is DependencyStatus {
  if (!value || typeof value !== "object") return false;
  const item = value as Record<string, unknown>;
  return (
    ["ready", "unavailable", "missing_extension", "missing_model"].includes(String(item.status)) &&
    typeof item.detail === "string"
  );
}

export function parseReadiness(value: unknown): Readiness {
  if (!value || typeof value !== "object") throw new Error("Unexpected API response.");
  const report = value as Record<string, unknown>;
  const dependencies = report.dependencies as Record<string, unknown> | undefined;
  if (
    !["ready", "not_ready"].includes(String(report.status)) ||
    !dependencies || !isDependency(dependencies.database) || !isDependency(dependencies.ollama)
  ) throw new Error("Unexpected API response.");
  return value as Readiness;
}

export async function fetchReadiness(signal?: AbortSignal): Promise<Readiness> {
  const response = await fetch("/api/ready", { signal, cache: "no-store" });
  // A 503 carries the useful dependency report, not a generic network error.
  if (!response.ok && response.status !== 503) throw new Error("The API could not complete the check.");
  return parseReadiness(await response.json());
}
