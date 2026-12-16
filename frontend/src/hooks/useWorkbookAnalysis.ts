import { useState } from "react";
import { analyzeWorkbook } from "../services/api";
import type { WorkbookAnalysis } from "../types/workbook";

type Session = { analysis: WorkbookAnalysis; file: File; headerRow?: number };

export function useWorkbookAnalysis() {
  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  async function analyze(file: File, headerRow?: number) {
    setLoading(true);
    setError("");
    try {
      const analysis = await analyzeWorkbook(file, headerRow);
      setSession({ file, headerRow, analysis });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Analyse impossible.");
    } finally {
      setLoading(false);
    }
  }
  function reset() {
    setSession(null);
    setError("");
  }
  return { session, loading, error, analyze, reset };
}
