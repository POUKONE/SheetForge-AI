from io import BytesIO

from openpyxl import Workbook

from backend.app.services.formula_extractor import (
    classify_formula,
    extract_references,
    parse_conditional_formula,
    analyze_formula,
    extract_workbook_formulas,
)


def test_conditional_classification():

    formula = '=IF(C2<10,"Reorder","Available")'

    assert classify_formula(formula) == "conditional"


def test_aggregation_classification():

    formula = "=SUM(A1:A10)"

    assert classify_formula(formula) == "aggregation"


def test_arithmetic_classification():

    formula = "=B2*C2"

    assert classify_formula(formula) == "arithmetic"


def test_lookup_classification():

    formula = "=VLOOKUP(A2,Products!A:B,2,FALSE)"

    assert classify_formula(formula) == "lookup"


def test_extract_references():

    formula = "=A1+B2+C3"

    references = extract_references(formula)

    assert references == ["A1", "B2", "C3"]


def test_extract_range():

    formula = "=SUM(A1:A10)"

    assert extract_references(formula) == ["A1:A10"]


def test_parse_conditional():

    formula = '=IF(C2<10,"Reorder","Available")'

    rule = parse_conditional_formula(formula)

    assert rule is not None
    assert rule["reference"] == "C2"
    assert rule["operator"] == "<"
    assert rule["threshold"] == 10
    assert rule["true_value"] == "Reorder"
    assert rule["false_value"] == "Available"


def test_french_formula():

    formula = '=SI(C2<10;"Commander";"Disponible")'

    rule = parse_conditional_formula(formula)

    assert rule is not None
    assert rule["threshold"] == 10


def test_absolute_reference():

    formula = '=IF($C$2>=100,"High","Low")'

    rule = parse_conditional_formula(formula)

    assert rule is not None
    assert rule["reference"] == "$C$2"
    assert rule["operator"] == ">="


def test_unsupported_formula():

    formula = "=SUM(A1:A10)"

    rule = parse_conditional_formula(formula)

    assert rule is None


def test_human_review_required():

    result = analyze_formula(
        '=IF(C2<10,"Reorder","Available")',
        "E2",
        "Products",
    )

    assert result["requires_human_review"] is True
    assert result["source"] == "Products!E2"


def test_extract_workbook_formulas():

    workbook = Workbook()

    sheet = workbook.active
    sheet.title = "Products"

    sheet.append(["Product", "Price", "Stock", "Status"])

    sheet.append([
        "Mouse",
        20,
        5,
        '=IF(C2<10,"Reorder","Available")',
    ])

    sheet.append([
        "Keyboard",
        30,
        15,
        '=IF(C3<10,"Reorder","Available")',
    ])

    buffer = BytesIO()
    workbook.save(buffer)
    workbook.close()

    result = extract_workbook_formulas(
        "products.xlsx",
        buffer.getvalue(),
    )

    assert result["total_formulas"] == 2
    assert result["supported_formulas"] == 2
    assert result["formulas"][0]["cell"] == "D2"