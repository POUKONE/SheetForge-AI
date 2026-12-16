import { upload } from "./api";
import type { AgentResponse } from "../types/agent";

export function sendAgentMessage(file: File, source: string, message: string, headerRow?: number) {
  return upload<AgentResponse>("/api/agent/workbook", file, headerRow,
    { message, rule_source: source, language: "fr" }, 150000);
}
