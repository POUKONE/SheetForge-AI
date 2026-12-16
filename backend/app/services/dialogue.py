"""Small, verifiable French shortcuts and explanations for the analytical chat."""
import re
import unicodedata
from backend.app.services.query_engine import Plan, Condition


def norm(text):
    return "".join(c for c in unicodedata.normalize("NFD", str(text).casefold())
                   if not unicodedata.combining(c)).strip(" .?!").replace("’", "'")


def number(x):
    return f"{x:,.2f}".rstrip("0").rstrip(".").replace(",", " ").replace(".", ",")


def territories(frame, text):
    """Match category values locally. Never send a sample of raw rows to Ollama."""
    matches = {}
    for col in frame.columns:
        if frame[col].nunique(dropna=True) > 250:
            continue
        found = []
        for v in frame[col].dropna().unique():
            if not isinstance(v, str) or v.startswith("=") or len(v.strip()) < 2:
                continue
            if re.search(r"(?<!\w)" + re.escape(norm(v)) + r"(?!\w)", text):
                found.append(v)
        if found:
            matches[col] = found
    return matches


def quick_analysis(message, frame, previous):
    text = norm(message)
    names = {norm(c): c for c in frame.columns}
    if re.search(r"\b(benefice|profit|marge|rentabilite)\w*", text) and not any(
            re.search("benefice|profit|marge|cout|charge", c) for c in names):
        raise ValueError("Je ne peux pas établir la rentabilité. La feuille ne précise ni les coûts ni le bénéfice. Je peux comparer les montants des ventes.")
    if previous and text.startswith("et "):
        options = territories(frame,text)
        if len(options) == 1:
            col, terms = next(iter(options.items()))
            if len(terms) == 1 and text[3:] in {prefix+norm(terms[0]) for prefix in ("", "en ", "uniquement ", "seulement ", "pour ", "a ")}:
                filters = [c for c in previous.filters if c.column != col]
                if previous.filter_column and previous.filter_column != col:
                    filters.append(Condition(column=previous.filter_column, comparison=previous.comparison, value=previous.value))
                if len(filters)>3:
                    raise ValueError("Quatre filtres maximum.")
                changes = dict(filters=filters,filter_column=col,comparison="=",value=terms[0])
                if previous.group_by == col:
                    changes.update(group_by=None,compare_values=[],limit=10,order="desc")
                return previous.model_copy(update=changes)
    if text.startswith("pourquoi ") and text != "pourquoi cet ecart":
        raise ValueError("Ces lignes ne suffisent pas à prouver une cause. Quels groupes et quelle mesure veux-tu comparer ?")
    if previous and text in ("pourquoi", "explique cet ecart", "pourquoi cet ecart", "explique la difference"):
        if previous.operation == "sum" and previous.group_by:
            return previous
        raise ValueError("Pour décomposer un écart, commence par une somme par groupe.")
    top = re.fullmatch(r"top ([1-9]\d?) des (.+) par somme de (.+)",text)
    if top and top[2] in names and top[3] in names and int(top[1]) <= 50:
        return Plan(operation="sum",column=names[top[3]],group_by=names[top[2]],limit=int(top[1]))
    if re.search(r"[%]|(?:\b(?:sauf|hors|sans|pas|ou|entre le|avant|apres|depuis|moins de|plus de (?!chiffre|ventes)|superieur|inferieur|hausse|baisse|augment\w*|modifi\w*|supprim\w*|taux|part|evolution|mediane|mois|jour|annee|trimestre|semaine)\b)|[<>=]",text):
        return None
    if not re.search(r"compar|classe|top |meilleur|plus (?:eleve|grand)|le plus|chiffre d'affaires|ventes|montant|commandes|somme|moyenne|panier moyen", text):
        return None
    if re.search(r"\b(ouest|sud|nord|trouve|liste|affiche chaque|conseil|recommande|prevision|meilleurs clients|prevoir|predi\w*|risque|tendance|ventilation|periode|ratio|pourcentage|evolue|croissance|ecart type|par rapport|clients? uniques?)\b",text):
        return None
    if any(re.search(r"\b"+month+r"\b",text) for month in "janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre".split()):
        return None
    if re.search(r"\d", re.sub(r"\btop \d+\b|\b\d+ (?:villes|produits|sites)\b", "", text)):
        return None
    metrics = [col for key,col in names.items() if re.search(r"\b"+re.escape(key)+r"\b",text)
               and any(type(x) in (float,int) for x in frame[col].dropna().head(10))]
    if len(metrics) > 1:
        return None
    measure = metrics[0] if metrics else None
    if not measure and re.search(r"ventes|chiffre d'affaires|panier moyen|montant",text):
        measure = names.get("montant") or names.get("chiffre d'affaires")
    count = bool(re.search(r"(?:nombre|combien) (?:de |d')?(?:commandes|ventes|lignes)", text))
    if not measure and not count:
        return None
    if re.search(r"\b(?:maximum|minimum|plus faible|moins|max|min|distinct\w*)\b",text):
        return None
    found = territories(frame,text)
    if ("compar" in text or " vs " in text) and not any(len(vals)>1 for vals in found.values()):
        return None
    if not found and not re.search(r"\btop |le plus|par |classement", text):
        return None
    if re.search(r"\b(?:a|pour|en|chez|sur) \w+",text) and not found:
        return None
    dims = [col for key,col in names.items() if col != measure and re.search(
        r"\b(?:par |quelles? |quels? |top \d+ (?:des )?|les (?:\d+ |trois |deux |cinq )?)"
        + re.escape(key) + r"s?\b",text)]
    pairs = [k for k,v in found.items() if len(v)>1]
    if len(set(dims + pairs)) > 1:
        return None
    group = (pairs or dims or [None])[0]
    if "compar" in text and not group:
        return None
    if ("top " in text or " par " in text) and not group:
        return None
    if any(len(v)>2 for v in found.values()):
        return None
    conditions = [Condition(column=k, comparison="=", value=v[0]) for k,v in found.items() if len(v)==1]
    if len(conditions)>4:
        return None
    match = re.search(r"\b(?:top |les |quelles? |quels? )?(trois|deux|cinq|\d+)\b",text)
    limit = {"trois":3,"deux":2,"cinq":5}.get(match[1],0) if match else 10
    if match and not limit:
        limit = int(match[1])
    if not 1 <= limit <= 50:
        raise ValueError("Choisis un classement de 1 à 50 groupes.")
    op = "count" if count else "avg" if "moyen" in text else "sum"
    return Plan(operation=op, column=None if count else measure, group_by=group,
                limit=limit if group else 10, filters=conditions,
                compare_values=found[pairs[0]] if pairs else [])


def explain(result, plan):
    rows = result["rows"]
    if not plan.group_by:
        return None
    if not rows or rows[0]["result"] is None:
        return "Aucune valeur numérique disponible pour ce classement."
    first = rows[0]
    title = str(first["group"] if first["group"] is not None else "(vide)")
    desc = f'{title} arrive en tête avec {number(first["result"])}.' if plan.order == "desc" else f'{title} a la valeur la plus faible ({number(first["result"])}).'
    if len(rows) < 2 or rows[1]["result"] is None:
        return desc
    a,b = rows[:2]
    gap = abs(a["result"]-b["result"])
    if gap == 0:
        desc = f'{title} et {b["group"]} sont à égalité ({number(a["result"])}).'
    else:
        desc += f' L’écart avec {b["group"]} est de {number(gap)}.'
    if plan.operation == "sum":
        n,m = a["rows"]-a["missing"], b["rows"]-b["missing"]
        if n and m:
            desc += (f' {title} compte {n} valeurs, en moyenne {number(a["result"]/n)}, '
                     f'contre {m} pour {b["group"]}, en moyenne {number(b["result"]/m)}.')
            if a["result"]>b["result"] and n>m and a["result"]/n<b["result"]/m:
                desc += " Le volume plus élevé compense la moyenne plus faible."
    return desc


def overview(frame):
    n = len(frame)
    missing = frame.isna().sum().sort_values(ascending=False)
    blanks = [f"{k} ({v})" for k,v in missing.items() if v>0]
    notes = [f"{n} lignes, {len(frame.columns)} colonnes et {int(frame.duplicated().sum())} lignes dupliquées à l’identique.",
             "Colonnes les plus incomplètes : " + ", ".join(blanks[:3]) + "." if blanks else "Aucune cellule vide détectée."]
    for name in frame.columns:
        series = frame[name].dropna()
        if series.empty or any(isinstance(v,str) and v.startswith("=") for v in series):
            continue
        if all(type(v) in (float,int) for v in series):
            notes.append(f"{name} varie de {number(series.min())} à {number(series.max())}. Moyenne de {number(series.mean())} sur {len(series)} valeurs.")
        elif 1 < series.nunique() <= min(50,n//2) and all(isinstance(v,str) for v in series):
            counts = series.value_counts()
            notes.append(f"{name} : « {counts.index[0]} » figure parmi les valeurs les plus fréquentes ({int(counts.iloc[0])} lignes sur {n}).")
        if len(notes) >= 7:
            break
    return notes
