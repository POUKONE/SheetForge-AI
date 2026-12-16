from .catalog import catalog
from backend.app.schemas.workbook import (
    WorkbookAnalysisResponse,
    WorkbookSummary,
)

from backend.app.services.data_profiler import (
    profile_workbook,
)

from backend.app.services.formula_extractor import (
    read_with_formulas,
)

from backend.app.services.relationship_detector import (
    detect_relationships,
)


def analyze_workbook(
    filename: str,
    content: bytes,
    header_row: int | None = None,
) -> WorkbookAnalysisResponse:
    """Coordinate all workbook analysis services."""

    sheets, formula_analysis = read_with_formulas(filename, content, header_row=header_row)
    data_profile = profile_workbook(sheets)
    prepared = catalog(filename, content, header_row, sheets=sheets)
    data_profile["chat_index"] = {
        n: {k:f.attrs[k] for k in ("recomputed","unsupported","links","fallback")}
        for n,f in prepared.items()
    }
    data_profile["import_report"] = {
        name: {"header_row": frame.attrs["header_row"],
               "header_edits": frame.attrs["header_edits"]}
        for name, frame in sheets.items()
    }

    # 4. Détection des relations
    relationship_analysis = detect_relationships(sheets)

    # 5. Calcul du nombre total de colonnes
    total_columns = sum(
        len(dataframe.columns)
        for dataframe in sheets.values()
    )

    # 6. Construction du résumé
    summary = WorkbookSummary(
        total_sheets=data_profile["total_sheets"],
        total_rows=data_profile["total_rows"],
        total_columns=total_columns,
        total_missing_cells=data_profile[
            "total_missing_cells"
        ],
        total_duplicate_rows=data_profile[
            "total_duplicate_rows"
        ],
        total_formulas=formula_analysis[
            "total_formulas"
        ],
        supported_formulas=formula_analysis[
            "supported_formulas"
        ],
        total_relationships=relationship_analysis[
            "total_relationships"
        ],
    )

    # 7. Construction de la réponse finale
    return WorkbookAnalysisResponse(
        filename=filename,
        file_size_bytes=len(content),
        status="analysis_completed",
        summary=summary,
        data_profile=data_profile,
        formula_analysis=formula_analysis,
        relationship_analysis=relationship_analysis,
        requires_human_review=True,
    )
