import type { Geography, GeographyResponse } from "../types/geography";
import type { ModelInfo, ProviderStatus } from "../types/llm";
import type {
  CreateInvestigationRequest,
  Investigation,
  InvestigationEvent,
  InvestigationListResponse,
} from "../types/investigation";

export const API_BASE =
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";

async function request<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      Accept: "application/json",
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...options.headers,
    },
  });

  if (!response.ok) {
    const detail = await response.text().catch(() => "");
    throw new Error(
      `API request failed (${response.status})${
        detail ? `: ${detail.slice(0, 240)}` : ""
      }`,
    );
  }

  return response.json() as Promise<T>;
}

function unwrapGeographies(payload: GeographyResponse): Geography[] {
  if (Array.isArray(payload)) return payload;
  return payload.items ?? payload.geographies ?? payload.results ?? [];
}

export async function getGeographies(
  search = "",
  geographyType = "",
): Promise<Geography[]> {
  const params = new URLSearchParams({ limit: "100" });
  if (search.trim()) params.set("search", search.trim());
  if (geographyType) params.set("geography_type", geographyType);
  const payload = await request<GeographyResponse>(
    `/geographies?${params.toString()}`,
  );
  return unwrapGeographies(payload);
}

export async function getGeography(id: string): Promise<Geography> {
  return request(`/geographies/${encodeURIComponent(id)}`);
}

export async function getHealth(): Promise<{ status?: string }> {
  return request("/health");
}

export async function getProviders(): Promise<ProviderStatus[]> {
  return request("/llm/providers");
}

export async function getModels(provider: string): Promise<ModelInfo[]> {
  const params = new URLSearchParams({ provider });
  return request(`/llm/models?${params.toString()}`);
}

export async function getInvestigations(): Promise<InvestigationListResponse> {
  return request("/investigations?limit=50");
}

export async function getInvestigation(
  id: string,
): Promise<Investigation> {
  return request(`/investigations/${encodeURIComponent(id)}`);
}

export async function createInvestigation(
  data: CreateInvestigationRequest,
): Promise<Investigation> {
  return request("/investigations", {
    method: "POST",
    body: JSON.stringify(data),
  });
}

export async function runInvestigation(
  id: string,
  provider: string,
  model: string,
): Promise<{ id: string; status: string; message: string }> {
  return request(`/investigations/${encodeURIComponent(id)}/run`, {
    method: "POST",
    body: JSON.stringify({ provider, model }),
  });
}

export async function addInvestigationMessage(
  id: string,
  message: string,
  context?: Record<string, unknown>,
): Promise<InvestigationEvent> {
  return request(`/investigations/${encodeURIComponent(id)}/messages`, {
    method: "POST",
    body: JSON.stringify({ message, ...(context ? { context } : {}) }),
  });
}

export async function getInvestigationEvents(
  id: string,
  afterId?: string,
): Promise<InvestigationEvent[]> {
  const params = new URLSearchParams();
  if (afterId) params.set("after_id", afterId);
  const query = params.size ? `?${params.toString()}` : "";
  return request(
    `/investigations/${encodeURIComponent(id)}/events${query}`,
  );
}

export function createInvestigationEventSource(
  id: string,
  afterId?: string,
): EventSource {
  const params = new URLSearchParams();
  if (afterId) params.set("after_id", afterId);
  const query = params.size ? `?${params.toString()}` : "";
  return new EventSource(
    `${API_BASE}/investigations/${encodeURIComponent(id)}/stream${query}`,
  );
}
