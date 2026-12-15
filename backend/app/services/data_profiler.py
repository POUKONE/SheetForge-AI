from datetime import date, datetime
from numbers import Integral, Real

import pandas as pd


def normalize_value(value):
    """Treat empty strings and whitespace as missing values."""

    if isinstance(value, str) and not value.strip():
        return None

    return value


def is_formula(value) -> bool:
    """Identify possible Excel formulas."""

    return isinstance(value, str) and value.startswith("=")


def detect_column_type(series: pd.Series) -> str:
    """Infer the logical data type of a column."""

    values = series.dropna()

    if values.empty:
        return "empty"

    if values.map(is_formula).all():
        return "formula"

    if values.map(lambda x: isinstance(x, bool)).all():
        return "boolean"

    if values.map(
        lambda x: isinstance(x, Integral)
        and not isinstance(x, bool)
    ).all():
        return "integer"

    if values.map(
        lambda x: isinstance(x, Real)
        and not isinstance(x, bool)
    ).all():
        return "float"

    if values.map(
        lambda x: isinstance(x, (datetime, date))
    ).all():
        return "datetime"

    if values.map(
        lambda x: isinstance(x, str)
        and not is_formula(x)
    ).all():
        return "text"

    return "mixed"


def profile_column(series: pd.Series) -> dict:
    """Generate a quality report for a single column."""

    total_values = len(series)
    missing_values = int(series.isna().sum())
    unique_values = int(series.nunique(dropna=True))

    valid_values = total_values - missing_values

    completeness = (
        round(valid_values / total_values * 100, 2)
        if total_values > 0
        else 0.0
    )

    column_type = detect_column_type(series)

    formula_count = int(series.map(is_formula).sum())

    is_primary_key_candidate = (
        total_values > 1
        and missing_values == 0
        and unique_values == total_values
        and column_type in {"integer", "text"}
    )

    report = {
        "column_name": str(series.name),
        "data_type": column_type,
        "total_values": total_values,
        "missing_values": missing_values,
        "unique_values": unique_values,
        "duplicate_values": valid_values - unique_values,
        "completeness_percentage": completeness,
        "formula_count": formula_count,
        "is_primary_key_candidate": is_primary_key_candidate,
    }

    if column_type in {"integer", "float"}:
        numeric_values = pd.to_numeric(series.dropna())

        report["statistics"] = {
            "minimum": float(numeric_values.min()),
            "maximum": float(numeric_values.max()),
            "mean": round(float(numeric_values.mean()), 2),
            "median": round(float(numeric_values.median()), 2),
        }

    return report


def profile_sheet(
    sheet_name: str,
    dataframe: pd.DataFrame,
) -> dict:
    """Analyze the structure and quality of a worksheet."""

    dataframe = dataframe.map(normalize_value).astype(object)

    total_rows, total_columns = dataframe.shape

    total_cells = total_rows * total_columns

    missing_cells = int(dataframe.isna().sum().sum())

    duplicate_rows = int(dataframe.duplicated().sum())

    completeness = (
        round(
            (total_cells - missing_cells)
            / total_cells * 100,
            2,
        )
        if total_cells > 0
        else 0.0
    )

    columns = [
        profile_column(dataframe[column])
        for column in dataframe.columns
    ]

    primary_key_candidates = [
        column["column_name"]
        for column in columns
        if column["is_primary_key_candidate"]
    ]

    return {
        "sheet_name": sheet_name,
        "total_rows": total_rows,
        "total_columns": total_columns,
        "missing_cells": missing_cells,
        "duplicate_rows": duplicate_rows,
        "completeness_percentage": completeness,
        "primary_key_candidates": primary_key_candidates,
        "columns": columns,
    }


def profile_workbook(
    sheets: dict[str, pd.DataFrame],
) -> dict:
    """Generate a complete workbook diagnostic."""

    reports = [
        profile_sheet(name, dataframe)
        for name, dataframe in sheets.items()
    ]

    return {
        "total_sheets": len(reports),
        "total_rows": sum(
            report["total_rows"]
            for report in reports
        ),
        "total_missing_cells": sum(
            report["missing_cells"]
            for report in reports
        ),
        "total_duplicate_rows": sum(
            report["duplicate_rows"]
            for report in reports
        ),
        "sheets": reports,
    }