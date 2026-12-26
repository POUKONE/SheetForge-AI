"""Read-only threshold simulation for simple Excel IF / SI formulas."""

import math
import operator
import re
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

import pandas as pd
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from openpyxl.utils import get_column_letter
from openpyxl.utils.cell import coordinate_to_tuple
from openpyxl.utils.exceptions import InvalidFileException

from backend.app.services.excel_reader import MAX_FILE_SIZE, read_excel_file
from backend.app.services.formula_extractor import parse_conditional_formula

router = APIRouter(prefix="/api/workbooks", tags=["Impact Simulation"])

SUPPORTED_OPERATORS = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
    "=": operator.eq,
    "<>": operator.ne,
}
def _is_number(value) -> bool:
    """Reject missing values, numeric strings, booleans and infinities."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False

def _locate(sheets: dict, source: str):
    """Resolve a sheet and a target cell, including 'My Sheet'!$D$2."""
    name, separator, cell = source.strip().rpartition("!")
    name = name.strip()
    cell = cell.strip().upper()
    if not separator or not re.fullmatch(r"\$?[A-Z]{1,3}\$?[1-9][0-9]{0,6}", cell):
        raise ValueError("Cellule de règle invalide. Exemple : Produits!E2.")

    if name.startswith("'") and name.endswith("'"):
        name = name[1:-1].replace("''", "'")
    matches = [key for key in sheets if key.casefold() == name.casefold()]
    if len(matches) != 1:
        available = ", ".join(sheets)
        raise ValueError(f"Feuille « {name} » introuvable. Feuilles disponibles : {available}.")

    name = matches[0]
    frame = sheets[name]
    row, col = coordinate_to_tuple(cell.replace("$", ""))
    lines = frame.attrs.get("excel_rows", range(2, len(frame) + 2))
    if not (row in lines and 1 <= col <= len(frame.columns)):
        raise ValueError("Choisis une cellule de formule située dans les données de la feuille.")
    return name, frame, row, col

def _read_rule(formula, row: int, target: int, width: int) -> dict:
    """Normalize rules so copies on different rows can be compared."""
    if not isinstance(formula, str):
        raise ValueError("Formule absente.")
    rule = parse_conditional_formula(formula)
    if not rule or rule["operator"] not in SUPPORTED_OPERATORS:
        raise ValueError("Il faut une formule IF ou SI simple avec un seuil numérique.")
    if not _is_number(rule["threshold"]):
        raise ValueError("Le seuil de la formule est invalide.")
    if rule["true_value"] == rule["false_value"]:
        raise ValueError("Les deux résultats de la formule sont identiques.")

    ref = rule["reference"].upper().replace("$", "")
    try:
        source_row, source_col = coordinate_to_tuple(ref)
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise ValueError("La référence de la formule est invalide.") from exc
    if source_row != row or not 1 <= source_col <= width:
        raise ValueError("La formule doit utiliser une colonne de la même ligne.")
    if source_col == target:
        raise ValueError("La formule fait référence à elle-même.")

    return {
        "source_index": source_col,
        "operator": rule["operator"],
        "current_threshold": rule["threshold"],
        "true_value": rule["true_value"],
        "false_value": rule["false_value"],
    }

def simulate(sheets: dict, rule_source: str, proposed_threshold: int | float) -> dict:
    """Compare two thresholds without writing to the workbook or calling an AI."""
    if not _is_number(proposed_threshold):
        raise ValueError("Le seuil proposé doit être un nombre fini.")

    name, frame, row, target = _locate(sheets, rule_source)
    width = len(frame.columns)
    lines = frame.attrs.get("excel_rows", range(2, len(frame) + 2))
    formula = frame.iat[lines.index(row), target - 1]
    rule = _read_rule(formula, row, target, width)
    source = rule["source_index"]
    current = rule["current_threshold"]
    compare = SUPPORTED_OPERATORS[rule["operator"]]
    yes, no = rule["true_value"], rule["false_value"]
    source_letter = get_column_letter(source)
    target_letter = get_column_letter(target)

    before = after = 0
    changes = []
    skipped = []

    for line, values in zip(lines, frame.itertuples(index=False, name=None), strict=True):
        try:
            candidate = _read_rule(values[target - 1], line, target, width)
            if candidate != rule:
                raise ValueError("Règle différente sur cette ligne.")
            value = values[source - 1]
            if pd.isna(value):
                raise ValueError("Valeur absente.")
            if not _is_number(value):
                raise ValueError("La valeur n’est pas un nombre.")
        except ValueError as exc:
            skipped.append({"row": line, "reason": str(exc)})
            continue

        old = compare(value, current)
        new = compare(value, proposed_threshold)
        before += int(old)
        after += int(new)
        if old != new:
            changes.append({
                "row": line,
                "source_cell": f"{name}!{source_letter}{line}",
                "target_cell": f"{name}!{target_letter}{line}",
                "source_value": value,
                "before": yes if old else no,
                "after": yes if new else no,
            })

    total = len(frame)
    processed = total - len(skipped)
    if not processed:
        raise ValueError("Aucune ligne compatible avec cette simulation.")

    # For equality tests, rows can change in both directions at once.
    delta = after - before
    return {
        "status": "partial" if skipped else "complete",
        "worksheet": name,
        "rule_source": rule_source.strip(),
        "original_formula": formula,
        "business_rule": {
            "source_column": frame.columns[source - 1],
            "target_column": frame.columns[target - 1],
            "operator": rule["operator"],
            "current_threshold": current,
            "proposed_threshold": proposed_threshold,
            "true_value": yes,
            "false_value": no,
        },
        "summary": {
            "total_rows": total,
            "processed_rows": processed,
            "skipped_rows": len(skipped),
            "before_count": before,
            "after_count": after,
            "delta": delta,
            "change_percent": round(100 * delta / before, 2) if before else None,
            "affected_rows": len(changes),
            "impact_rate": round(100 * len(changes) / processed, 2),
            "coverage_rate": round(100 * processed / total, 2),
        },
        "changes": changes,
        "skipped_details": skipped,
        "requires_human_review": True,
        "applied": False,
        "ai_calls": 0,
    }
@router.post(
    "/simulate",
    responses={
        400: {"description": "Invalid workbook, cell or formula"},
        413: {"description": "Workbook exceeds the file size limit"},
        422: {"description": "Invalid request parameters"},
    },
)
def simulate_business_rule(
    file: UploadFile = File(...),
    header_row: int | None = Form(None, ge=0, description="Blank: first nonempty row. 0: no headers. Otherwise Excel row number, all sheets."),
    rule_source: str = Form(..., min_length=3, max_length=150),
    proposed_threshold: float = Form(...),
):
    """Preview a rule change. The original workbook remains unchanged."""
    if not math.isfinite(proposed_threshold):
        raise HTTPException(422, "Le seuil doit être un nombre valide.")

    content = file.file.read(MAX_FILE_SIZE + 1)
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(413, "Le fichier dépasse 5 Mo.")

    try:
        sheets = read_excel_file(file.filename or "", content, header_row=header_row)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except (BadZipFile, ParseError, InvalidFileException, KeyError, IndexError, EOFError) as exc:
        raise HTTPException(400, "Le fichier Excel est endommagé ou invalide.") from exc

    try:
        return simulate(sheets, rule_source, proposed_threshold)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
