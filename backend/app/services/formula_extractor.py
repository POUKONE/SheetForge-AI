import re
from io import BytesIO

from openpyxl import load_workbook
from openpyxl.formula.tokenizer import Tokenizer, TokenizerError

from backend.app.services.excel_reader import (
    validate_excel_file,
    MAX_ROWS,
    MAX_COLUMNS,
    MAX_SHEETS,
)


CONDITIONAL_PATTERN = re.compile(
    r'^\s*=\s*(?:IF|SI)\s*\('
    r'\s*(\$?[A-Z]{1,3}\$?\d+)'
    r'\s*(>=|<=|<>|>|<|=)'
    r'\s*(-?\d+(?:\.\d+)?)'
    r'\s*([,;])\s*"([^"]*)"'
    r'\s*\4\s*"([^"]*)"'
    r'\s*\)\s*$',
    re.IGNORECASE,
)


def classify_formula(formula: str) -> str:
    """Identify the main formula category."""

    normalized = formula.strip().upper()

    categories = {
        "conditional": ("IF", "SI", "IFS"),
        "aggregation": (
            "SUM",
            "SOMME",
            "AVERAGE",
            "MOYENNE",
            "COUNT",
            "MAX",
            "MIN",
        ),
        "lookup": (
            "VLOOKUP",
            "RECHERCHEV",
            "XLOOKUP",
            "INDEX",
            "MATCH",
        ),
        "logical": ("AND", "OR", "NOT", "ET", "OU"),
        "date": ("TODAY", "NOW", "DATE"),
        "text": ("CONCAT", "LEFT", "RIGHT", "TRIM"),
    }

    match = re.match(
        r"^=\s*([A-Z.]+)\s*\(",
        normalized,
    )

    if match:
        function_name = match.group(1)

        for category, functions in categories.items():
            if function_name in functions:
                return category

        return "unknown"

    if re.fullmatch(
        r"=[A-Z0-9.$()+*/^\s-]+",
        normalized,
    ) and re.search(r"[+*/^-]", normalized):
        return "arithmetic"

    return "unknown"


def extract_references(formula: str) -> list[str]:
    """Extract Excel references without evaluating formulas."""

    try:
        tokens = Tokenizer(formula).items
    except (TokenizerError, IndexError, ValueError):
        return []

    references = [
        token.value
        for token in tokens
        if token.type == "OPERAND"
        and token.subtype == "RANGE"
    ]

    return list(dict.fromkeys(references))


def parse_conditional_formula(formula: str) -> dict | None:
    """Convert a simple IF or SI formula into structured data."""

    match = CONDITIONAL_PATTERN.fullmatch(formula)

    if not match:
        return None

    reference = match.group(1).upper()
    operator = match.group(2)
    raw_threshold = match.group(3)

    threshold = (
        float(raw_threshold)
        if "." in raw_threshold
        else int(raw_threshold)
    )

    return {
        "rule_type": "conditional",
        "reference": reference,
        "operator": operator,
        "threshold": threshold,
        "true_value": match.group(5),
        "false_value": match.group(6),
    }


def analyze_formula(
    formula: str,
    cell_address: str,
    sheet_name: str,
) -> dict:
    """Generate an explainable formula diagnostic."""

    category = classify_formula(formula)

    references = extract_references(formula)

    business_rule = None

    if category == "conditional":
        business_rule = parse_conditional_formula(formula)

    return {
        "sheet_name": sheet_name,
        "cell": cell_address,
        "source": f"{sheet_name}!{cell_address}",
        "formula": formula,
        "category": category,
        "references": references,
        "business_rule": business_rule,
        "interpretation_supported": business_rule is not None,
        "requires_human_review": True,
    }


def extract_workbook_formulas(
    filename: str,
    content: bytes,
) -> dict:
    """Extract and classify workbook formulas."""

    validate_excel_file(filename, content)

    workbook = load_workbook(
        BytesIO(content),
        read_only=True,
        data_only=False,
        keep_links=False,
    )

    formulas = []
    total_rows = 0

    try:
        if len(workbook.worksheets) > MAX_SHEETS:
            raise ValueError("Too many worksheets.")

        for sheet in workbook.worksheets:

            sheet.reset_dimensions()

            for row_number, row in enumerate(
                sheet.iter_rows(),
                start=1,
            ):
                if len(row) > MAX_COLUMNS:
                    raise ValueError("Too many columns.")

                if row_number > 1:
                    total_rows += 1

                if total_rows > MAX_ROWS:
                    raise ValueError("Workbook row limit exceeded.")

                for cell in row:

                    if cell.data_type != "f":
                        continue

                    if not isinstance(cell.value, str):
                        formulas.append({
                            "sheet_name": sheet.title,
                            "cell": cell.coordinate,
                            "source": f"{sheet.title}!{cell.coordinate}",
                            "formula": getattr(cell.value, "text", None),
                            "category": "unsupported",
                            "references": [],
                            "business_rule": None,
                            "interpretation_supported": False,
                            "requires_human_review": True,
                        })
                        continue

                    analysis = analyze_formula(
                        formula=cell.value,
                        cell_address=cell.coordinate,
                        sheet_name=sheet.title,
                    )

                    formulas.append(analysis)

        supported_count = sum(
            item["interpretation_supported"]
            for item in formulas
        )

        return {
            "total_formulas": len(formulas),
            "supported_formulas": supported_count,
            "unsupported_formulas": (
                len(formulas) - supported_count
            ),
            "formulas": formulas,
        }

    finally:
        workbook.close()