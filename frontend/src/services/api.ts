import type { WorkbookAnalysis } from "../types/workbook";

const base = (import.meta.env.VITE_API_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");

export async function upload<T>(path: string, file: File, headerRow?: number,
  fields: Record<string, string> = {}, timeout = 60000): Promise<T> {
  const form = new FormData();
  form.set("file", file);
  if (headerRow !== undefined) form.set("header_row", String(headerRow));
  for (const [key, value] of Object.entries(fields)) form.set(key, value);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    const response = await fetch(base + path, { method: "POST", body: form, signal: controller.signal });
    const data = await response.json().catch(() => null);
    if (!response.ok || !data) {
      const detail = data?.detail;
      throw new Error(typeof detail === "string" ? detail : Array.isArray(detail)
        ? detail.map(item => item.msg).join(" · ") : "Réponse API invalide · HTTP " + response.status);
    }
    return data as T;
  } catch (error) {
    if (controller.signal.aborted) throw new Error("Délai dépassé. Réessaie dans un instant.");
    if (error instanceof TypeError) throw new Error("Connexion impossible. Vérifie FastAPI et VITE_API_URL.");
    throw error;
  } finally {
    clearTimeout(timer);
  }
}

export function analyzeWorkbook(file: File, headerRow?: number) {
  return upload<WorkbookAnalysis>("/api/workbooks/analyze", file, headerRow);
}
