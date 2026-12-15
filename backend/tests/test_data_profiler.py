import pandas as pd

from backend.app.services.data_profiler import (
    detect_column_type,
    profile_column,
    profile_sheet,
    profile_workbook,
)


def create_dataframe():

    return pd.DataFrame({
        "ID": ["001", "002", "003", "004"],
        "Product": ["Mouse", "Keyboard", "Mouse", "Screen"],
        "Price": [15.5, 25.0, None, 150.0],
        "Stock": [10, 5, 10, 20],
    })


def test_detect_integer():

    series = pd.Series([1, 2, 3, 4], dtype=object)

    assert detect_column_type(series) == "integer"


def test_detect_text():

    series = pd.Series(["001", "002", "003"])

    assert detect_column_type(series) == "text"


def test_detect_float():

    series = pd.Series([10.5, 25.8, 30.2])

    assert detect_column_type(series) == "float"


def test_detect_formula():

    series = pd.Series([
        "=A2+B2",
        "=A3+B3",
    ])

    assert detect_column_type(series) == "formula"


def test_missing_values():

    dataframe = create_dataframe()

    report = profile_column(dataframe["Price"])

    assert report["missing_values"] == 1
    assert report["completeness_percentage"] == 75.0


def test_primary_key_candidate():

    dataframe = create_dataframe()

    report = profile_column(dataframe["ID"])

    assert report["is_primary_key_candidate"] is True


def test_duplicate_values():

    dataframe = create_dataframe()

    report = profile_column(dataframe["Product"])

    assert report["duplicate_values"] == 1
    assert report["unique_values"] == 3


def test_numeric_statistics():

    dataframe = create_dataframe()

    report = profile_column(dataframe["Stock"])

    assert report["statistics"]["minimum"] == 5
    assert report["statistics"]["maximum"] == 20
    assert report["statistics"]["mean"] == 11.25


def test_sheet_profile():

    dataframe = create_dataframe()

    report = profile_sheet("Products", dataframe)

    assert report["total_rows"] == 4
    assert report["total_columns"] == 4
    assert report["missing_cells"] == 1
    assert report["completeness_percentage"] == 93.75


def test_workbook_profile():

    sheets = {
        "Products": create_dataframe(),
        "Clients": create_dataframe(),
    }

    report = profile_workbook(sheets)

    assert report["total_sheets"] == 2
    assert report["total_rows"] == 8
    assert report["total_missing_cells"] == 2