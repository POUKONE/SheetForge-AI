"""Aggregates over approved fields only. Column expressions come from server-side indices."""
from datetime import date, datetime
import math


# Columns computed from a date, named in filters as « Mois · Date ».
MONTH_OF = "Mois · "
YEAR_OF = "Année · "


def month_key(value):
    if isinstance(value, date):
        return value.strftime("%Y-%m") if value == value else None
    if not isinstance(value, str):
        return None
    raw = value.strip()
    try:
        if "/" in raw:
            return datetime.strptime(raw, "%d/%m/%Y").strftime("%Y-%m")
        d = date.fromisoformat(raw + "-01" if len(raw) == 7 else raw[:10])
        return d.isoformat()[:7]
    except ValueError:
        return None


def year_key(value):
    key = month_key(value)
    return key and key[:4]


def day_key(value):
    """Full date only. A cell holding just a month gives None."""
    if month_key(value) is None or (isinstance(value, str) and len(value.strip()) == 7):
        return None
    if isinstance(value, date):
        return value.strftime("%Y-%m-%d")
    raw = value.strip()
    return datetime.strptime(raw, "%d/%m/%Y").date().isoformat() if "/" in raw else raw[:10]


def derive(frame, alias):
    """Name of the date column behind a computed month or year, with its reader."""
    for prefix, read in ((MONTH_OF, month_key), (YEAR_OF, year_key)):
        if alias not in frame and alias.startswith(prefix):
            return alias[len(prefix):], read
    return None


def summary(db, spec, index, col, base, args, metric, group, total, month):
    module = spec["modules"][index]
    fields = module["fields"]
    link = next((e for e in spec["links"] if e["child"] == index), None)
    dimension = link["key"] if link else next(
        (f["name"] for f in fields if f["role"] == "référence"), module["group"])
    extra = next((f["name"] for f in fields if f["role"] == "mesure"
                  and f["kind"] == "number" and f["name"] != module["measure"]), None)
    unique = f"count(distinct {col(dimension)})" if dimension else "NULL"
    mean = f"avg({col(extra)})" if extra else "NULL"
    _, distinct, average = db.execute(f"SELECT count(*),{unique},{mean}" + base, args).fetchone()
    rule_field = next((f for f in fields if f["rule"] and f["name"] == module["group"]),None)
    matches = None
    if rule_field:
        expected = rule_field["rule"]["true_value"]
        matches = db.execute("SELECT count(*)" + base + f" AND {group}=?",[*args,str(expected)]).fetchone()[0]
    distribution = []
    if group:
        distribution = [dict(name=k, count=n) for k,n in db.execute(
            f"SELECT {group},count(*)" + base + " GROUP BY 1 ORDER BY 2 DESC,1 LIMIT 5",args)]
    remainder = total - sum(item["count"] for item in distribution)
    if group and remainder:
        distribution.append(dict(name="Autres groupes (cumul)",count=remainder))
    series = []
    skipped = 0
    if month:
        skipped = db.execute("SELECT count(*)" + base + f" AND {month} IS NULL", args).fetchone()[0]
        series = [dict(name=k,value=v) for k,v in db.execute(
            f"SELECT {month},{metric}" + base + f" AND {month} IS NOT NULL GROUP BY 1 ORDER BY 1 DESC LIMIT 12",args)][::-1]
    breakdown = []
    if link and series and distinct and distinct <= 4 and module["agg"] == "sum":
        ref = col(dimension)
        by_key = {}
        for key, period, amount in db.execute(
            f"SELECT {ref},{month},{metric}" + base + f" AND {month}>=? GROUP BY 1,2 ORDER BY 1,2",
            [*args, series[0]["name"]]):
            by_key.setdefault(key, {})[period] = amount
        if None not in by_key:
            breakdown = [dict(name=str(key), values=[points.get(item["name"]) for item in series])
                         for key, points in by_key.items()]
    return dict(matches=matches,breakdown=breakdown,dimension=dimension, distinct=distinct, extra=extra,
                average=average if average is not None and math.isfinite(average) else None,
                distribution=distribution, series=series, skipped=skipped)
