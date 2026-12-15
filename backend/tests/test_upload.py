from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import Workbook

from backend.app.main import app


client = TestClient(app)

ENDPOINT = "/api/workbooks/analyze"

EXCEL_MIME = (
    "application/vnd.openxmlformats-officedocument"
    ".spreadsheetml.sheet"
)


def create_workbook():

    workbook = Workbook()

    products = workbook.active
    products.title = "Products"

    products.append([
        "Product_ID",
        "Name",
        "Stock",
        "Supplier_ID",
        "Status",
    ])

    products.append([
        "P001",
        "Mouse",
        5,
        "S001",
        '=IF(C2<10,"Reorder","Available")',
    ])

    products.append([
        "P002",
        "Keyboard",
        20,
        "S001",
        '=IF(C3<10,"Reorder","Available")',
    ])

    suppliers = workbook.create_sheet("Suppliers")

    suppliers.append(["Supplier_ID", "Name"])
    suppliers.append(["S001", "Supplier A"])
    suppliers.append(["S002", "Supplier B"])

    buffer = BytesIO()

    workbook.save(buffer)
    workbook.close()

    return buffer.getvalue()


def upload_workbook():

    return client.post(
        ENDPOINT,
        files={
            "file": (
                "demo.xlsx",
                create_workbook(),
                EXCEL_MIME,
            )
        },
    )


def test_successful_upload():

    response = upload_workbook()

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "analysis_completed"
    assert data["filename"] == "demo.xlsx"


def test_workbook_summary():

    data = upload_workbook().json()

    assert data["summary"]["total_sheets"] == 2
    assert data["summary"]["total_rows"] == 4
    assert data["summary"]["total_columns"] == 7


def test_formula_detection():

    data = upload_workbook().json()

    assert data["summary"]["total_formulas"] == 2
    assert data["summary"]["supported_formulas"] == 2


def test_relationship_detection():

    data = upload_workbook().json()

    assert data["summary"]["total_relationships"] == 1


def test_human_review():

    data = upload_workbook().json()

    assert data["requires_human_review"] is True


def test_invalid_extension():

    response = client.post(
        ENDPOINT,
        files={
            "file": (
                "document.pdf",
                b"test",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 400


def test_empty_file():

    response = client.post(
        ENDPOINT,
        files={
            "file": (
                "empty.xlsx",
                b"",
                EXCEL_MIME,
            )
        },
    )

    assert response.status_code == 400


def test_large_file():

    response = client.post(
        ENDPOINT,
        files={
            "file": (
                "large.xlsx",
                b"x" * 5_000_001,
                EXCEL_MIME,
            )
        },
    )

    assert response.status_code == 413


def test_corrupted_file():

    response = client.post(
        ENDPOINT,
        files={
            "file": (
                "corrupted.xlsx",
                b"invalid",
                EXCEL_MIME,
            )
        },
    )

    assert response.status_code == 422