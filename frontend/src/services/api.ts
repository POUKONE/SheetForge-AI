import { authHeader } from "../account/supabase";
import type { WorkbookAnalysis } from "../types/workbook";

export const base = (import.meta.env.VITE_API_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");

export const OFFLINE = "Connexion au service impossible. Vérifie ta connexion internet, puis réessaie.";

export const SIGNED_OUT = "sheetforge:signed-out";
/** The session is missing or expired: let AccountProvider ask for a sign-in. */
export function watchSession(status: number) {
  if (status === 401) window.dispatchEvent(new Event(SIGNED_OUT));
}

export async function upload<T>(path: string, file: File, headerRow?: number,
  fields: Record<string, string> = {}, timeout = 60000, stop?: AbortSignal): Promise<T> {
  const form = new FormData();
  form.set("file", file);
  if (headerRow !== undefined) form.set("header_row", String(headerRow));
  for (const [key, value] of Object.entries(fields)) form.set(key, value);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  stop?.addEventListener("abort", () => controller.abort());
  try {
    const response = await fetch(base + path, { method: "POST", headers: await authHeader(), body: form, signal: controller.signal });
    const data = await response.json().catch(() => null);
    if (!response.ok || !data) {
      watchSession(response.status);
      const detail = data?.detail;
      throw new Error(typeof detail === "string" ? detail : Array.isArray(detail)
        ? "Demande refusée. Vérifie les valeurs saisies." : "Le service a rencontré un problème. Réessaie dans un instant.");
    }
    return data as T;
  } catch (error) {
    if (stop?.aborted) throw new Error("Réponse arrêtée.");
    if (controller.signal.aborted) throw new Error("Délai dépassé. Réessaie dans un instant.");
    if (error instanceof TypeError) throw new Error(OFFLINE);
    throw error;
  } finally {
    clearTimeout(timer);
  }
}

export function analyzeWorkbook(file: File, headerRow?: number) {
  return upload<WorkbookAnalysis>("/api/workbooks/analyze", file, headerRow);
}
