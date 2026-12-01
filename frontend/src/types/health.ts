export type DependencyStatus = {
  status: "ready" | "unavailable" | "missing_extension" | "missing_model";
  detail: string;
};

export type Readiness = {
  status: "ready" | "not_ready";
  dependencies: { database: DependencyStatus; ollama: DependencyStatus };
};
