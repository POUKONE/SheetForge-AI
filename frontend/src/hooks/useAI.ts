import { useEffect, useState } from "react";
import { authHeader } from "../account/supabase";
import { base } from "../services/api";

export type AIStatus = {name: string; model: string; hosted: boolean; limit: number | null; used: number | null; full: boolean};

/** Which model the server uses. Change `refresh` after a question to update the calls left. */
export function useAI(refresh: unknown = 0) {
  const [ai, setAI] = useState<AIStatus>();
  useEffect(() => {
    let live = true;
    void (async () => {
      try {
        const response = await fetch(base + "/api/agent/ai", {headers: await authHeader()});
        if (response.ok) {
          const data = await response.json() as AIStatus;
          if (live) setAI(data);
        }
      } catch {
        // The label is optional. Real errors appear with the answers.
      }
    })();
    return () => { live = false; };
  }, [refresh]);
  return ai;
}

/** « gemini-3.5-flash-lite » is shown as « Gemini ». */
export function modelLabel(model?: string) {
  return !model ? "l’IA" : /gemini/i.test(model) ? "Gemini" : /qwen/i.test(model) ? "Qwen" : model;
}

/** « Gemini » or « Qwen local ». Neutral until the server has answered. */
export function aiLabel(ai?: AIStatus) {
  return !ai ? "l’IA" : ai.hosted ? ai.name : ai.name + " local";
}

export function privacyNotice(ai?: AIStatus) {
  return ai?.hosted
    ? "Le contenu du classeur, tes questions et les résultats sont envoyés à Google (" + ai.name + ") pour comprendre ton activité et rédiger les réponses. Les valeurs des colonnes dont le titre désigne une personne, un contact, un commentaire ou un secret sont masquées."
    : "";
}
