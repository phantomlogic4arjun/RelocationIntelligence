export type ProviderStatus = {
  provider: "ollama" | "openrouter";
  configured: boolean;
  default_model: string | null;
};

export type ModelInfo = {
  provider: string;
  id: string;
  name: string;
  context_length: number | null;
  input_price_per_million: number | null;
  output_price_per_million: number | null;
};
