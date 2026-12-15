from typing import Any

from pydantic import BaseModel


class WorkbookSummary(BaseModel):

    total_sheets: int
    total_rows: int
    total_columns: int
    total_missing_cells: int
    total_duplicate_rows: int
    total_formulas: int
    supported_formulas: int
    total_relationships: int


class WorkbookAnalysisResponse(BaseModel):

    filename: str
    file_size_bytes: int
    status: str
    summary: WorkbookSummary
    data_profile: dict[str, Any]
    formula_analysis: dict[str, Any]
    relationship_analysis: dict[str, Any]
    requires_human_review: bool = True