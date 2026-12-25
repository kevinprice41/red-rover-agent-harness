async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: {
      "content-type": "application/json",
      ...(init?.headers || {}),
    },
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error((body as { detail?: string; error?: string }).detail || (body as { error?: string }).error || `${response.status} ${path}`);
  }
  return body as T;
}

export type Scope = {
  namespace?: string;
  corpus?: string;
  generation?: number;
  kinds?: string[];
  collections?: { read?: string[]; write?: string[] };
  refs?: string[];
  query?: string;
  tags?: Record<string, unknown>;
};

export type Status = {
  service: string;
  environmentId: string;
  store: string;
  gateway: boolean;
  litellm: boolean;
  registryDigest: string;
  namespaces: string[];
  workflows: string[];
  codeModes?: string[];
};

export type Capability = {
  id: string;
  version: string;
  kind: string;
  name?: string;
  description?: string;
  scope?: string;
};

export type Waiting = {
  prompt?: string;
  source?: string;
  stepId?: string;
  gate?: string;
  questions?: { id?: string; prompt?: string }[];
};

export type ProgressStep = {
  id?: string;
  type?: string;
  capability?: string;
  status?: string;
};

export type RunProgress = {
  revision?: number;
  stepCount?: number;
  completedCount?: number;
  currentStep?: { stepId?: string; label?: string; text?: string; thought?: string; status?: string } | null;
  steps?: ProgressStep[];
};

export type RunEvent = {
  seq?: number;
  type: string;
  stepId?: string;
  label?: string;
  text?: string;
  thought?: string;
  at?: string;
};

export type Run = {
  run_id: string;
  session_id: string;
  namespace?: string;
  scope?: Scope;
  goal: string;
  status: string;
  generation: number;
  workflow?: string;
  plan?: { workflow?: string; citations?: string[]; steps?: { id: string; type: string; capability: string }[] };
  output?: { selection?: { component: string; version: string; entityId: string }; citations?: string[]; result?: unknown; codeMode?: string };
  checkpoints?: { step_id: string; status: string }[];
  waiting?: Waiting;
  error?: string;
  progress?: RunProgress;
};

export const api = {
  status: () => request<Status>("/v1/status"),
  registry: (scope: Scope = {}, kind?: string) =>
    request<{ capabilities: Capability[] }>("/v1/registry", { method: "POST", body: JSON.stringify({ scope, kind }) }),
  dial: (scope: Scope, ref?: string) =>
    request<Record<string, unknown>>("/v1/registry/dial", { method: "POST", body: JSON.stringify({ scope, ref }) }),
  runs: () => request<{ runs: Run[] }>("/v1/runs"),
  start: (payload: Record<string, unknown>) => request<Run>("/v1/runs", { method: "POST", body: JSON.stringify(payload) }),
  input: (runId: string, payload: Record<string, unknown>) => request<Run>(`/v1/runs/${runId}/input`, { method: "POST", body: JSON.stringify(payload) }),
  run: (runId: string) => request<Run>(`/v1/runs/${runId}`),
  events: async function* (runId: string, signal?: AbortSignal): AsyncGenerator<RunEvent> {
    const response = await fetch(`/v1/runs/${runId}/events`, { signal });
    if (!response.ok || !response.body) throw new Error(`${response.status} /v1/runs/${runId}/events`);
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const chunks = buffer.split("\n\n");
      buffer = chunks.pop() || "";
      for (const chunk of chunks) {
        const line = chunk.split("\n").find((item) => item.startsWith("data: "));
        if (!line) continue;
        yield JSON.parse(line.slice(6)) as RunEvent;
      }
    }
  },
  session: (sessionId: string) => request<Record<string, unknown>>(`/v1/sessions/${sessionId}`),
  docs: () => request<{ pages: string[] }>("/api/docs"),
  doc: async (page: string) => {
    const response = await fetch(`/api/docs/${page}`);
    if (!response.ok) throw new Error(`missing ${page}`);
    return response.text();
  },
};
