export type InvestigationEvent = {
  id: string;
  event_type: string;
  actor_type: string;
  actor_name: string;
  recipient: string | null;
  message: string;
  reason: string | null;
  payload: Record<string, unknown>;
  created_at: string;
};

export type Investigation = {
  id: string;
  name: string | null;
  description: string | null;
  status: string;
  input_json: Record<string, unknown>;
  created_at: string;
  events: InvestigationEvent[];
};

export type InvestigationListItem = Omit<Investigation, "input_json" | "events">;

export type InvestigationListResponse = {
  items: InvestigationListItem[];
  total: number;
  limit: number;
  offset: number;
};

export type CreateInvestigationRequest = {
  question: string;
  name?: string;
  context?: Record<string, unknown>;
};
