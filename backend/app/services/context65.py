"""Read-only comparison evidence. Use the same SQL engine and filters as the chat."""
from statistics import quantiles
from math import isfinite
from .dialogue import number
from .query_engine import run_query


def grouped(frame, plan, axis):
    filters = [c for c in plan.filters if c.column != axis]
    result = run_query(frame, plan.model_copy(update=dict(filters=filters, group_by=axis, limit=50)))
    if result["groups"] > 50:
        return {}
    return {r["group"]: r for r in result["rows"]}


def history(frame, plan, axis, month, value):
    series = grouped(frame, plan, axis)
    prior = sorted(k for k in series if isinstance(k, str) and k < month)
    if len(prior) < 8 or any(series[k]["missing"] or series[k]["result"] is None for k in prior):
        return None
    q1, _, q3 = quantiles([series[k]["result"] for k in prior], n=4, method="inclusive")
    margin = 1.5 * (q3 - q1)
    lo, hi = q1 - margin, q3 + margin
    if not all(map(isfinite, (lo, hi))) or lo <= value <= hi:
        return None
    return (f"Valeur atypique en {month} · {number(value)} hors de [{number(lo)} ; {number(hi)}] "
            f"sur {len(prior)} mois antérieurs disponibles ({prior[0]} à {prior[-1]}, règle de Tukey). "
            "Vérifie la couverture mensuelle et la saisonnalité avant de conclure.")


def peers(frame, old, current, axis, selected, a, b):
    left, right = (grouped(frame, p, axis) for p in (old, current))
    if not left or not right:
        return []
    if left.keys() != right.keys() or None in left:
        return [f"Les groupes de {axis} diffèrent ou sont incomplets. Vérifie le périmètre avant de comparer."]
    if len(left) < 2 or selected not in left:
        return []
    if any(r["missing"] or r["result"] is None for rows in (left,right) for r in rows.values()):
        return [f"Certaines valeurs manquent par {axis}. Vérifie les données avant de répartir l’écart."]
    changes = {k: right[k]["result"] - v["result"] for k,v in left.items()}
    if not all(map(isfinite, changes.values())):
        return []
    lines = []
    others = [k for k in changes if k != selected and left[k]["result"] > 0]
    if a > 0 and others:
        k = max(others, key=lambda x: abs(changes[x]))
        rate = 100 * changes[k] / left[k]["result"]
        gap = 100 * (b-a) / a - rate
        if isfinite(rate) and isfinite(gap):
            lines.append(f"Comparaison par {axis} · {k} passe de {number(left[k]['result'])} à "
                         f"{number(right[k]['result'])} ({number(rate)} %). Écart de taux "
                         f"({selected} moins {k}) · {number(gap)} points. "
                         "Groupe de comparaison choisi selon le plus grand écart absolu parmi les autres groupes à base positive.")
    if current.operation in ("sum","count"):
        net = sum(changes.values())
        if isfinite(net) and net and number(net) not in ("0","-0"):
            k = max(changes, key=lambda x: changes[x] if net > 0 else -changes[x])
            share = 100 * changes[k] / net
            if isfinite(share):
                lines.append(f"Sur les {len(left)} groupes de {axis}, la variation totale est de {number(net)}. "
                             f"Première contribution dans ce sens · {k}, {number(changes[k])} "
                             f"({number(share)} % de l’écart net)."+
                             (" Des mouvements opposés se compensent." if any(v*net<0 for v in changes.values()) else ""))
    return lines


def enrich(answer, before, frame, old, current, roles, months):
    source = answer["baseline_filter"]["column"]
    a, b = before["rows"][0], answer["rows"][0]
    x, y = a["result"], b["result"]
    notes = answer["commentary"]
    if current.operation not in ("sum","avg","count","min","max"):
        return
    if a["missing"] or b["missing"]:
        notes.append(f"Valeurs absentes · {a['missing']} puis {b['missing']}. Vérifie la couverture des deux sélections.")
        return
    if current.column in frame.attrs.get("fallback", {}):
        notes.append("Des zéros de substitution figurent dans cette colonne. Vérifie les formules sources.")
        return
    if current.operation == "sum" and a["rows"] != b["rows"]:
        notes.append(f"Le nombre de lignes change. Moyenne par ligne · {number(x/a['rows'])} puis {number(y/b['rows'])}.")
    if min(a["rows"], b["rows"]) == 1:
        notes.append("Au moins une sélection repose sur une seule ligne. Vérifie que la collecte est complète.")
    if source not in months:
        return
    month = next(c.value for c in current.filters if c.column == source)
    dimensions = [c for c in current.filters if roles[c.column]=="dimension" and c.comparison=="="]
    if len(dimensions)==1:
        dim = dimensions[0]
        notes.extend(peers(frame,old,current,dim.column,dim.value,x,y))
    history_note = history(frame,current,source,month,y)
    if history_note:
        notes.append(history_note)
    # First additional numeric measure in workbook order. No correlation inferred.
    used = {c.column for c in current.filters} | {current.column}
    for col, role in roles.items():
        if role!="mesure" or col in used or col in frame.attrs.get("fallback",{}):
            continue
        rows = [run_query(frame,p.model_copy(update=dict(operation="avg",column=col)))["rows"][0]
                for p in (old,current)]
        if all(r["result"] is not None and not r["missing"] for r in rows):
            notes.append(f"Sur les mêmes lignes, la moyenne de {col} passe de {number(rows[0]['result'])} "
                         f"à {number(rows[1]['result'])}. Cette comparaison ne démontre aucun lien statistique.")
            answer["sources"].append(f"{answer['worksheet']}.{col} · moyenne, mêmes filtres")
        break
    answer["choices"] = ["Tous les mois"]
    if current.operation=="sum":
        answer["choices"].append("Et la moyenne ?")
