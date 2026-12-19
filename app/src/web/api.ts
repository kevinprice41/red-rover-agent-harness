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

export type Status = {
  service: string;
  environmentId: string;
  store: string;
  gateway: boolean;
  litellm: boolean;
  registryDigest: string;
  products: string[];
  workflows: string[];
};

export type Capability = {
  id: string;
  version: string;
  kind: string;
  name?: string;
  description?: string;
  productScope?: string;
};

export type Run = {
  run_id: string;
  session_id: string;
  product_id: string;
  goal: string;
  status: string;
  generation: number;
  workflow?: string;
  plan?: { workflow?: string; citations?: string[]; steps?: { id: string; type: string; capability: string }[] };
  output?: { selection?: { component: string; version: string; entityId: string }; citations?: string[] };
  checkpoints?: { step_id: string; status: string }[];
  error?: string;
};

export const api = {
  status: () => request<Status>("/v1/status"),
  registry: (kind?: string) => request<{ capabilities: Capability[] }>(`/v1/registry${kind ? `?kind=${kind}` : ""}`),
  runs: () => request<{ runs: Run[] }>("/v1/runs"),
  start: (payload: Record<string, unknown>) => request<Run>("/v1/runs", { method: "POST", body: JSON.stringify(payload) }),
  run: (runId: string) => request<Run>(`/v1/runs/${runId}`),
  session: (sessionId: string) => request<Record<string, unknown>>(`/v1/sessions/${sessionId}`),
  docs: () => request<{ pages: string[] }>("/api/docs"),
  doc: async (page: string) => {
    const response = await fetch(`/api/docs/${page}`);
    if (!response.ok) throw new Error(`missing ${page}`);
    return response.text();
  },
};
