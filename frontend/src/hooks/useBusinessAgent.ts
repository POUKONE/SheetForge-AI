import type { RuleGroup } from "../utils/workbookRules";
import { useState } from "react";

import { sendAgentMessage } from "../services/agentApi";

import type {
  AgentResponse,
  ChatMessage,
} from "../types/agent";


export function useBusinessAgent(
  file: File, rule: RuleGroup, headerRow?: number
) {
  const [model, setModel] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([{
    role: "assistant",
    content: `Règle détectée en ${rule.source} · ${rule.count} formules associées. Si ${rule.input} ${rule.operator} ${rule.threshold}, ${rule.output} vaut « ${rule.true_value} ». Sinon, « ${rule.false_value} ». Quel seuil veux-tu simuler ?`,
  }]);

  const [loading, setLoading] = useState(false);

  const [error, setError] = useState("");

  const [proposal, setProposal] =
    useState<AgentResponse | null>(null);

  const [totalTokens, setTotalTokens] = useState(0);

  const [apiCalls, setApiCalls] = useState(0);


  const sendMessage = async (message: string) => {

    const trimmedMessage = message.trim();

    if (!trimmedMessage || loading) {
      return;
    }

    setProposal(null);
    setLoading(true);
    setError("");

    setMessages((previous) => [
      ...previous,
      {
        role: "user",
        content: trimmedMessage,
      },
    ]);

    try {

      const response = await sendAgentMessage(file, rule.source, trimmedMessage, headerRow);
      setModel(response.model);

      setMessages((previous) => [
        ...previous,
        {
          role: "assistant",
          content: response.message,
        },
      ]);

      setTotalTokens(
        (previous) =>
          previous + (response.usage.total_tokens ?? 0)
      );

      setApiCalls(
        (previous) =>
          previous + response.usage.api_calls
      );

      if (
        response.action === "change_threshold" &&
        response.requires_human_review && response.simulation &&
        response.proposed_threshold !== null
      ) {
        setProposal(response);
      } else {
        setProposal(null);
      }

    } catch (err) {

      setProposal(null);

      setError(
        err instanceof Error
          ? err.message
          : "Ta demande n’a pas pu être traitée."
      );

    } finally {

      setLoading(false);

    }
  };


  const rejectProposal = () => {

    setProposal(null);

    setMessages((previous) => [
      ...previous,
      {
        role: "assistant",
        content:
          "Proposition refusée. Le fichier reste inchangé.",
      },
    ]);
  };


  return {
    model,
    messages,
    loading,
    error,
    proposal,
    totalTokens,
    apiCalls,
    sendMessage,
    rejectProposal,
  };
}
