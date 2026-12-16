import type { BusinessRule, WorkbookAnalysis } from "../types/workbook";

export type RuleGroup = BusinessRule & {
  source: string;
  input: string;
  output: string;
  count: number;
};

function address(raw: string) {
  const match = /^\$?([A-Z]+)\$?([1-9]\d*)$/i.exec(raw);
  if (!match) return null;
  let col = 0;
  for (const char of match[1].toUpperCase()) col = col * 26 + char.charCodeAt(0) - 64;
  return { col: col - 1, row: Number(match[2]) };
}

export function workbookRules(analysis: WorkbookAnalysis): RuleGroup[] {
  const sheets = new Map(analysis.data_profile.sheets.map(s => [s.sheet_name, s.columns]));
  const groups = new Map<string, RuleGroup>();
  for (const formula of analysis.formula_analysis.formulas) {
    const rule = formula.business_rule;
    if (!formula.interpretation_supported || !rule || !Number.isFinite(rule.threshold)
      || !["<", "<=", ">", ">=", "=", "<>"].includes(rule.operator)
      || rule.true_value === rule.false_value) continue;
    const columns = sheets.get(formula.sheet_name);
    const from = address(rule.reference);
    const to = address(formula.cell);
    if (!from || !to || from.row !== to.row || from.col === to.col) continue;
    const input = columns?.[from.col]?.column_name;
    const output = columns?.[to.col]?.column_name;
    if (!input || !output) continue;
    const key = JSON.stringify([formula.sheet_name, from.col, to.col, rule.operator,
      rule.threshold, rule.true_value, rule.false_value]);
    const existing = groups.get(key);
    if (existing) existing.count++;
    else groups.set(key, { ...rule, source: formula.source, input, output, count: 1 });
  }
  return Array.from(groups.values());
}
