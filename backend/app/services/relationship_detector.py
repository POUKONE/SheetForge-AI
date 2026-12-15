import re
import unicodedata

import pandas as pd

from backend.app.services.data_profiler import (
    detect_column_type,
    normalize_value,
)


MIN_MATCH_RATIO = 0.80


def normalize_name(name: str) -> str:
    """Normalize names for column comparison."""

    name = unicodedata.normalize("NFKD", str(name))

    name = "".join(
        character
        for character in name
        if not unicodedata.combining(character)
    )

    return re.sub(r"[^a-z0-9]", "", name.lower())


def normalize_series(series: pd.Series) -> pd.Series:
    """Clean whitespace while preserving textual identifiers."""

    def clean(value):
        value = normalize_value(value)

        if isinstance(value, str):
            return value.strip()

        return value

    return pd.Series(
        [clean(value) for value in series],
        index=series.index,
        dtype=object,
    )


def is_candidate_key(series: pd.Series) -> bool:
    """Check whether a column can be a candidate key."""

    if series.empty:
        return False

    if series.isna().any():
        return False

    if not series.is_unique:
        return False

    data_type = detect_column_type(series)

    return data_type in {"integer", "text"}


def names_are_related(
    source_column: str,
    target_column: str,
    target_sheet: str,
) -> bool:
    """Compare identifier conventions in French and English."""

    source = normalize_name(source_column)
    target = normalize_name(target_column)

    entity = normalize_name(target_sheet).removesuffix("s")

    key_names = {
        "id",
        "code",
        "reference",
        "ref",
        "sku",
    }

    if target in key_names:
        return source in {
            entity,
            f"{entity}{target}",
            f"{target}{entity}",
        }

    if source == target:
        return any(
            target.startswith(key)
            or target.endswith(key)
            for key in key_names
        )

    return False


def calculate_match_ratio(
    source: pd.Series,
    target: pd.Series,
) -> float:
    """Calculate how many populated source values match."""

    source_values = source.dropna()
    target_values = target.dropna()

    if source_values.empty or target_values.empty:
        return 0.0

    matches = source_values.isin(target_values)

    return float(matches.mean())


def find_orphan_values(
    source: pd.Series,
    target: pd.Series,
) -> list:
    """Find identifiers missing from the target table."""

    source_values = source.dropna()
    target_values = target.dropna()

    orphans = source_values[
        ~source_values.isin(target_values)
    ]

    return orphans.drop_duplicates().tolist()


def detect_relationships(
    sheets: dict[str, pd.DataFrame],
) -> dict:
    """Discover potential relationships between worksheets."""

    relationships = []

    normalized_sheets = {
        sheet_name: {
            column: normalize_series(dataframe[column])
            for column in dataframe.columns
        }
        for sheet_name, dataframe in sheets.items()
    }

    candidate_keys = {
        sheet_name: [
            column
            for column, series in columns.items()
            if is_candidate_key(series)
        ]
        for sheet_name, columns in normalized_sheets.items()
    }

    for source_name, source_columns in normalized_sheets.items():

        for target_name, target_columns in normalized_sheets.items():

            if source_name == target_name:
                continue

            for source_column, source_series in source_columns.items():

                for target_column in candidate_keys[target_name]:

                    if not names_are_related(
                        source_column,
                        target_column,
                        target_name,
                    ):
                        continue

                    target_series = target_columns[target_column]

                    if (
                        detect_column_type(source_series)
                        != detect_column_type(target_series)
                    ):
                        continue

                    match_ratio = calculate_match_ratio(
                        source_series,
                        target_series,
                    )

                    if match_ratio < MIN_MATCH_RATIO:
                        continue

                    orphans = find_orphan_values(
                        source_series,
                        target_series,
                    )

                    populated = source_series.dropna()

                    orphan_rows = int(
                        (~populated.isin(target_series)).sum()
                    )

                    relationship = {
                        "source_table": source_name,
                        "source_column": source_column,
                        "target_table": target_name,
                        "target_column": target_column,
                        "observed_cardinality": (
                            "one-to-one"
                            if populated.is_unique
                            else "many-to-one"
                        ),
                        "match_percentage": round(
                            match_ratio * 100,
                            2,
                        ),
                        "orphan_count": orphan_rows,
                        "orphan_values": orphans[:10],
                        "missing_values": int(
                            source_series.isna().sum()
                        ),
                        "requires_human_review": True,
                        "status": "pending_review",
                    }

                    relationships.append(relationship)

    return {
        "total_relationships": len(relationships),
        "relationships": relationships,
    }