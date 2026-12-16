import re
from openpyxl.formula.tokenizer import Tokenizer, TokenizerError
from backend.app.services.excel_reader import read_excel_file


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


def read_with_formulas(filename: str, content: bytes, *, header_row=None):
    """Count every formula but limit the detailed response on wide sheets."""
    details = []
    total = supported = 0

    def collect(name, cell):
        nonlocal total, supported
        formula = cell.value
        total += 1
        if len(details) >= 10_000:
            if isinstance(formula, str) and parse_conditional_formula(formula):
                supported += 1
            return
        if isinstance(formula, str):
            item = analyze_formula(formula, cell.coordinate, name)
        else:
            item = analyze_formula("", cell.coordinate, name)
            item.update(category="unsupported", formula=getattr(formula, "text", None))
        supported += int(item["interpretation_supported"])
        details.append(item)

    sheets = read_excel_file(filename, content, on_formula=collect, header_row=header_row)
    return sheets, {
        "total_formulas": total,
        "supported_formulas": supported,
        "unsupported_formulas": total - supported,
        "formulas": details,
        "details_truncated": len(details) < total,
    }


def extract_workbook_formulas(filename: str, content: bytes) -> dict:
    return read_with_formulas(filename, content)[1]
