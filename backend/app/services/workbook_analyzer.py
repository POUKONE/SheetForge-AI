from backend.app.schemas.workbook import (
    WorkbookAnalysisResponse,
    WorkbookSummary,
)

from backend.app.services.excel_reader import (
    read_excel_file,
)

from backend.app.services.data_profiler import (
    profile_workbook,
)

from backend.app.services.formula_extractor import (
    extract_workbook_formulas,
)

from backend.app.services.relationship_detector import (
    detect_relationships,
)


def analyze_workbook(
    filename: str,
    content: bytes,
) -> WorkbookAnalysisResponse:
    """Coordinate all workbook analysis services."""

    # 1. Lecture du fichier Excel
    sheets = read_excel_file(filename, content)

    # 2. Analyse de la qualité des données
    data_profile = profile_workbook(sheets)

    # 3. Extraction des formules
    formula_analysis = extract_workbook_formulas(
        filename,
        content,
    )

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