export interface WorkbookSummary {
  total_sheets: number;
  total_rows: number;
  total_columns: number;
  total_missing_cells: number;
  total_duplicate_rows: number;
  total_formulas: number;
  supported_formulas: number;
  total_relationships: number;
}

export interface ColumnProfile {
  column_name: string;
  data_type: string;
  total_values: number;
  missing_values: number;
  unique_values: number;
  duplicate_values: number;
  completeness_percentage: number;
  formula_count: number;
  is_primary_key_candidate: boolean;
}

export interface SheetProfile {
  sheet_name: string;
  total_rows: number;
  total_columns: number;
  missing_cells: number;
  duplicate_rows: number;
  completeness_percentage: number;
  primary_key_candidates: string[];
  columns: ColumnProfile[];
}

export interface BusinessRule {
  rule_type: string;
  reference: string;
  operator: string;
  threshold: number;
  true_value: string;
  false_value: string;
}

export interface Formula {
  sheet_name: string;
  cell: string;
  source: string;
  formula: string | null;
  category: string;
  references: string[];
  business_rule: BusinessRule | null;
  interpretation_supported: boolean;
  requires_human_review: boolean;
}

export interface Relationship {
  source_table: string;
  source_column: string;
  target_table: string;
  target_column: string;
  observed_cardinality: string;
  match_percentage: number;
  orphan_count: number;
  orphan_values: (string | number)[];
  missing_values: number;
  requires_human_review: boolean;
  status: string;
}

export interface WorkbookAnalysis {
  filename: string;
  file_size_bytes: number;
  status: string;

  summary: WorkbookSummary;

  data_profile: {
    sheets: SheetProfile[];
    import_report?: Record<string, {
      header_row: number;
      header_edits: Array<{column: string; original: string; assigned: string}>;
    }>;
  };

  formula_analysis: {
    total_formulas: number;
    supported_formulas: number;
    unsupported_formulas: number;
    formulas: Formula[];
    details_truncated?: boolean;
  };

  relationship_analysis: {
    total_relationships: number;
    relationships: Relationship[];
  };

  requires_human_review: boolean;
}
