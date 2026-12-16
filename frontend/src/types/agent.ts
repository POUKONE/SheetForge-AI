export interface AgentRequest {
  message: string;
  current_threshold: number;
  rule_source: string;
}

export interface TokenUsage {
  input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
  api_calls: number;
}

export interface AgentResponse {
  model: string;
  message: string;
  action:
    | "change_threshold"
    | "explain_rule"
    | "clarify"
    | "unsupported";

  current_threshold: number;
  proposed_threshold: number | null;
  rule_source: string;
  requires_human_review: boolean;
  usage: TokenUsage;
  simulation?: {
    summary: {
      processed_rows: number;
      skipped_rows: number;
      before_count: number;
      after_count: number;
      affected_rows: number;
    };
    changes: Array<{ target_cell: string; before: string; after: string }>;
  } | null;
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}
