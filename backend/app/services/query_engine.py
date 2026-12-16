"""One-sheet analytical queries. All SQL fragments are controlled by this module."""
import math
import re
import sqlite3
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

try:
    import duckdb
except ModuleNotFoundError:
    duckdb = None


class Condition(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    column: str
    comparison: Literal["=", "!=", "<", ">", "<=", ">="]
    value: str | float | int


class Plan(BaseModel):
    filters: list[Condition] = Field(default_factory=list, max_length=4)
    compare_values: list[str] = Field(default_factory=list, max_length=2)
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    source_sheet: str | None = None
    operation: Literal["rate", "count", "sum", "avg", "min", "max", "distinct", "missing", "clarify"]
    column: str | None = None
    group_by: str | None = None
    filter_column: str | None = None
    comparison: Literal["=", "!=", "<", ">", "<=", ">="] | None = None
    value: str | int | float | None = None
    order: Literal["asc", "desc"] = "desc"
    limit: int = Field(default=10, ge=1, le=50)


LABELS = {"count": "Nombre de lignes", "sum": "Somme", "avg": "Moyenne",
          "min": "Minimum", "max": "Maximum", "distinct": "Valeurs distinctes",
          "missing": "Valeurs manquantes"}


def simple_plan(message, columns):
    """Match only complete questions. Send other phrasing to the local planner."""
    text = message.strip().rstrip(" ?!.").strip().casefold()
    if text in ("combien de lignes", "nombre de lignes", "how many rows"):
        return Plan(operation="count")
    prefixes = {"moyenne": "avg", "somme": "sum", "minimum": "min", "maximum": "max",
                "valeurs manquantes": "missing", "valeurs distinctes": "distinct",
                "average": "avg", "sum": "sum", "mean": "avg"}
    text = re.sub(r"^(quelle est la |quel est le |what is the )", "", text)
    if " par " in text:
        base, _, dimension = text.rpartition(" par ")
        match = next((name for name in columns if name.casefold() == dimension), None)
        if match and " par " not in base:
            simple = simple_plan(base, columns)
            if simple:
                return simple.model_copy(update={"group_by": match})
    for name in columns:
        for prefix, op in prefixes.items():
            for join in (" ", " de ", " des ", " du ", " of "):
                if text == prefix + join + name.casefold():
                    return Plan(operation=op, column=name)
    return None


def _clean(value):
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, str) and value.startswith("="):
        raise ValueError("Cette colonne contient des formules. Utilise une colonne de valeurs ou la simulation.")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("Valeur numérique non finie.")
    return value


def run_query(frame, plan: Plan):
    op = plan.operation
    if op == "clarify":
        raise ValueError("Précise le calcul et les colonnes. Exemple : somme de Montant par Ville.")
    if (op == "count") != (plan.column is None):
        raise ValueError("Indique la colonne à calculer, ou demande le nombre de lignes.")
    parts = (plan.filter_column, plan.comparison, plan.value)
    if any(v is not None for v in parts) and any(v is None for v in parts):
        raise ValueError("Le filtre est incomplet.")
    if plan.group_by is None and (plan.limit != 10 or plan.order != "desc"):
        raise ValueError("Quel groupe souhaites-tu classer ?")
    conditions = list(plan.filters)
    if plan.filter_column is not None:
        conditions.insert(0, Condition(column=plan.filter_column, comparison=plan.comparison, value=plan.value))
    if len(conditions) > 4:
        raise ValueError("Maximum quatre filtres par question.")
    if plan.compare_values and (not plan.group_by or len(set(plan.compare_values)) != 2 or plan.limit < 2):
        raise ValueError("Indique deux groupes distincts à comparer.")
    filter_cols = [f.column for f in conditions]
    cols = list(dict.fromkeys(c for c in [plan.column, plan.group_by, *filter_cols] if c is not None))
    ids, values, kinds = {}, {}, {}
    for i, col in enumerate(cols):
        if col not in frame.columns:
            raise ValueError(f"Colonne inconnue : {col}. Vérifie les en-têtes.")
        series = [_clean(x) for x in frame[col].tolist()]
        types = {"number" if type(x) in (int, float) else type(x).__name__
                 for x in series if x is not None}
        if len(types) > 1 and not (op == "missing" and col == plan.column
                                  and col not in [plan.group_by, *filter_cols]):
            raise ValueError(f"Types mélangés dans {col}. Vérifie les données.")
        numeric = types == {"number"}
        ids[col] = f"c{i}"
        kinds[col] = "DOUBLE" if numeric else "VARCHAR"
        values[col] = [x if numeric or x is None else str(x) for x in series]
    if op in ("sum", "avg", "min", "max") and kinds[plan.column] != "DOUBLE":
        raise ValueError("Choisis une colonne numérique non vide. Les nombres stockés en texte sont exclus.")

    target = ids.get(plan.column, "*")
    expr = {"count": "COUNT(*)", "distinct": f"COUNT(DISTINCT {target})",
            "missing": f"COUNT(*) - COUNT({target})",
            "sum": f"SUM({target})", "avg": f"AVG({target})",
            "max": f"MAX({target})", "min": f"MIN({target})"}[op]
    params, clauses, labels = [], [], []
    def literal(col, val):
        if kinds[col] == "DOUBLE":
            if type(val) not in (int,float):
                raise ValueError(f"{col} nécessite un nombre.")
            return val
        if not isinstance(val, str):
            raise ValueError(f"{col} nécessite un texte.")
        choices = {v for v in values[col] if v is not None and v.strip().casefold() == val.strip().casefold()}
        if len(choices) != 1:
            raise ValueError(f"Valeur absente ou ambiguë dans {col} : {val}.")
        return choices.pop()
    for f in conditions:
        if kinds[f.column] != "DOUBLE" and f.comparison not in ("=", "!="):
            raise ValueError("Pour le texte, utilise = ou !=.")
        params.append(literal(f.column, f.value))
        clauses.append(f"{ids[f.column]} {f.comparison} ?")
        labels.append(f"{f.column} {f.comparison} {params[-1]}")
    group = ids.get(plan.group_by)
    if plan.compare_values:
        clauses.append(f"{group} IN (?, ?)")
        params.extend(literal(plan.group_by,v) for v in plan.compare_values)
        labels.append(" vs ".join(plan.compare_values))
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    definitions = ", ".join(["rid INTEGER"] + [f"{ids[c]} {kinds[c]}" for c in cols])
    marks = ",".join(["?"] * (len(cols) + 1))
    db = duckdb.connect(":memory:") if duckdb else sqlite3.connect(":memory:")
    try:
        db.execute(f"CREATE TABLE records ({definitions})")
        lines = frame.attrs.get("excel_rows", range(2, len(frame) + 2))
        if duckdb:
            import pandas as pd
            incoming = pd.DataFrame({"rid": list(lines), **{ids[c]: values[c] for c in cols}})
            db.register("incoming", incoming)
            db.execute("INSERT INTO records SELECT * FROM incoming")
        else:
            db.executemany(f"INSERT INTO records VALUES ({marks})",
                           zip(lines, *(values[c] for c in cols)))
        matched = db.execute("SELECT COUNT(*) FROM records" + where, params).fetchone()[0]
        if not matched:
            raise ValueError("Aucune ligne ne correspond. Vérifie la feuille et le filtre.")
        sql = f"SELECT {group or 'NULL'}, {expr} AS metric, COUNT(*), COUNT({target}) FROM records" + where
        if group:
            sql = f"SELECT * FROM ({sql} GROUP BY {group}) AS grouped ORDER BY (metric IS NULL), metric {plan.order}, ({group} IS NULL), {group}"
        result = db.execute(sql, params).fetchall()
    finally:
        db.close()
    if plan.compare_values and len(result) != 2:
        raise ValueError("Les filtres ne laissent pas deux groupes à comparer.")
    if any(isinstance(v, float) and not math.isfinite(v) for _, v, _, _ in result):
        raise ValueError("Résultat hors limites numériques.")
    rows = [{"group": k, "result": v, "rows": n, "missing": n-valid}
            for k, v, n, valid in result[:plan.limit]]
    label = LABELS[op] + (f" · {plan.column}" if plan.column else "")
    if group:
        label += f" par {plan.group_by}"
    if where:
        label += " · " + " et ".join(labels)
    return {"label": label, "matched": matched, "total": len(frame),
            "groups": len(result), "rows": rows, "engine": "DuckDB" if duckdb else "SQLite"}
