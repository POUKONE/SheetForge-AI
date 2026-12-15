from io import BytesIO

import pytest
from openpyxl import Workbook

from backend.app.services.excel_reader import (
    read_excel_file,
    validate_excel_file,
)


def create_test_workbook():

    workbook = Workbook()

    products = workbook.active
    products.title = "Products"

    products.append(["ID", "Product", "Stock"])
    products.append(["00125", "USB Cable", 9])
    products.append(["125", "Adapter", 10])

    suppliers = workbook.create_sheet("Suppliers")

    suppliers.append(["ID", "Name"])
    suppliers.append(["F01", "Atlas"])

    buffer = BytesIO()
    workbook.save(buffer)
    workbook.close()

    return buffer.getvalue()


def test_valid_excel():

    content = create_test_workbook()

    sheets = read_excel_file("demo.xlsx", content)

    assert len(sheets) == 2
    assert "Products" in sheets
    assert "Suppliers" in sheets


def test_row_count():

    content = create_test_workbook()

    sheets = read_excel_file("demo.xlsx", content)

    assert len(sheets["Products"]) == 2


def test_preserve_identifiers():

    content = create_test_workbook()

    sheets = read_excel_file("demo.xlsx", content)

    assert sheets["Products"].iloc[0]["ID"] == "00125"
    assert sheets["Products"].iloc[1]["ID"] == "125"


def test_invalid_extension():

    with pytest.raises(ValueError):
        validate_excel_file("document.pdf", b"test")


def test_empty_file():

    with pytest.raises(ValueError):
        validate_excel_file("demo.xlsx", b"")


def test_corrupted_file():

    with pytest.raises(ValueError):
        validate_excel_file("demo.xlsx", b"invalid")


def test_file_too_large():

    with pytest.raises(ValueError):
        validate_excel_file(
            "demo.xlsx",
            b"x" * 5_000_001,
        )