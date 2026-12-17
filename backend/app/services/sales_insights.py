"""Conservative, local monthly comparisons on a single sales table."""
import re
from collections import defaultdict
from datetime import datetime, date
from decimal import Decimal
from .dialogue import norm, number
from .records import brief, numeric
from .semantic import tokens, has


FIELDS = {
    "amount": {"ca","chiffre d affaire","montant","montant ligne","ca ligne","revenue"},
    "order": {"commande","id commande","numero commande","n commande","order id"},
    "units": {"quantite","qty","unite","quantite vendue"},
    "client": {"id client","client","customer id"},
    "product": {"produit","article","id produit","product"},
    "date": {"date","date vente","date commande","date de commande"},
    "city": {"ville","city"},
}
MONTHS = "janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre".split()


def month(v):
    if isinstance(v, (datetime, date)):
        return v.strftime("%Y-%m")
    for fmt in ("%Y-%m-%d","%d/%m/%Y","%Y-%m"):
        try:
            return datetime.strptime(str(v),fmt).strftime("%Y-%m")
        except ValueError:
            pass
    return ""


def columns(f):
    return {k:[c for c in f if tokens(c) in labels] for k,labels in FIELDS.items()}


def structure(sheets):
    lines=[]
    for n,f in sheets.items():
        fields=columns(f)
        line=f"{n} · {len(f)} lignes"
        if len(fields["order"])==1:
            c=fields["order"][0]
            count=f[c].nunique()
            line+=f" · {count} commandes distinctes selon {c} · {int(f[c].isna().sum())} identifiants vides."
            if count<f[c].count():
                line+=" Plusieurs lignes par commande. Vérifie si le montant est par ligne ou répété."
            else:
                line+=" Une ligne par identifiant renseigné."
        else:
            keys=[c for c in f if tokens(c).startswith(("id ","code ")) and f[c].notna().all() and f[c].is_unique]
            line+=" · Clés candidates "+", ".join(keys) if keys else " · Unité à confirmer."
        for parent,key in f.attrs["links"]:
            line+=f" → {parent} via {key}."
        lines.append(line)
    return brief("Structure du classeur",lines)


def clarify(text,choices=()):
    return brief("Comparaison à préciser",[text],choices,kind="clarify")


def insights(sheets,q,preferred):
    t=tokens(q)
    if t in ("structure du classeur","explique la structure du classeur","que represente une ligne",
             "que represente chaque ligne","comment sont liees les feuille","quelle est la structure du classeur"):
        return structure(sheets)
    less=bool(re.search(r"achet\w* moins|moins achet\w*",t))
    why=bool(re.search(r"pourquoi|explique|contribu",t) and re.search(r"baisse|diminu|chute|recul",t)
             and (has(t,"ca") or has(t,"chiffre d affaire")))
    if not (less or why):
        return None
    options={n:columns(f) for n,f in sheets.items() if columns(f)["date"] and
             any(columns(f)[k] for k in ("amount","units","order"))}
    if not options:
        return clarify("Il me faut une date et une mesure de vente dans la même feuille.")
    if len(options)>1 and preferred not in options:
        return clarify("Quelle table de ventes utiliser ?",[f"Feuille [{n}] · {q}" for n in options])
    n=preferred if preferred in options else next(iter(options))
    f=sheets[n]
    fields=options[n]
    def field(k):
        return fields[k][0] if len(fields[k])==1 else None
    d,city,order=field("date"),field("city"),field("order")
    if not d:
        return clarify("Quelle colonne de date utiliser ? "+", ".join(fields["date"]))
    metrics={"montant":field("amount"),"commandes":order,"articles":field("units")}
    available=[k for k,v in metrics.items() if v]
    if less:
        explicit=[k for k in available if has(t,tokens(k)) or (k=="montant" and has(t,"ca"))]
        if not explicit and len(available)>1:
            return clarify("« Moins » peut concerner "+", ".join(available)+". Quel indicateur comparer ?",
                           [q+" ("+k+")" for k in available])
        if len(explicit)>1 or not available:
            return clarify("Indique une seule mesure de vente.")
        metric=(explicit or available)[0]
    else:
        metric="montant"
    m=metrics[metric]
    if not m:
        return clarify("Je ne peux pas isoler le chiffre d’affaires. Vérifie la colonne de montant.")
    dim=field("client") if less or has(t,"client") else field("product") or field("client")
    if has(t,"produit") and not less:
        dim=field("product")
    if not dim:
        return clarify("Je ne trouve pas de colonne unique pour le détail demandé (client ou produit).")
    if re.search(r"\b(hors|sauf|uniquement|trimestre|semaine|annee|depuis|avant|apres|hier|aujourd hui)\b",t):
        return clarify("Cette comparaison couvre deux mois entiers. Indique deux mois au format AAAA-MM et éventuellement une ville.")
    cities={norm(v) for v in f[city].dropna().unique() if has(t,tokens(v))} if city else set()
    if len(cities)>1 or (not cities and re.search(r"\ba [a-z]+",t) and not re.search(r"\ba ("+"|".join(MONTHS)+r")\b",t)):
        return clarify("Je ne peux pas isoler la ville demandée. Vérifie son nom et la colonne Ville.")
    indices=[i for i in f.index if not cities or norm(f.at[i,city]) in cities]
    periods={i:month(f.at[i,d]) for i in indices}
    dates=sorted(set(periods.values()))
    if "" in dates or len(dates)<2:
        return clarify("Il faut deux mois de données et des dates lisibles pour chaque ligne retenue.")
    requested=re.findall(r"\b\d{4}-\d{2}\b",q)
    named=[j for j,v in enumerate(MONTHS,1) if has(t,v)]
    if named:
        requested.extend(v for v in dates if int(v[-2:]) in named)
    if requested or named or re.search(r"\b\d{4}\b",q):
        if len(set(requested))!=2 or not set(requested)<=set(dates):
            return clarify("Indique deux mois disponibles au format AAAA-MM. "+", ".join(dates[-12:]))
        left,right=sorted(requested)
    else:
        left,right=dates[-2:]
    groups=defaultdict(lambda:[Decimal(0),Decimal(0)])
    seen=set()
    for i,period in periods.items():
        if period not in (left,right):
            continue
        key=f.at[i,dim]
        val=f.at[i,m]
        if key is None or str(key).startswith("="):
            return clarify(f"Des valeurs de {dim} sont absentes ou non résolues.")
        if metric=="commandes":
            if val is None or str(val).startswith("="):
                return clarify("Un identifiant de commande manque ou reste à calculer.")
            if (period,val,key) in seen:
                continue
            seen.add((period,val,key))
            value=Decimal(1)
        elif numeric(val):
            value=Decimal(str(val))
        else:
            return clarify(f"Vérifie les valeurs manquantes ou non numériques de {m}.")
        groups[key][int(period==right)]+=value
    before,after=map(sum,zip(*groups.values()))
    delta=before-after
    lines=[f"{n} · {m} par {dim} · "+(city+" = "+next(iter(cities)) if cities else "Toutes les villes"),
           f"{left} → {right} · {number(before)} → {number(after)}. Les mois peuvent être incomplets."]
    if metric=="montant" and order and f[order].duplicated().any():
        if tokens(m) not in ("montant ligne","ca ligne") and not has(t,"montant par ligne"):
            return clarify("Des commandes occupent plusieurs lignes. Le montant est-il propre à chaque ligne ou répété ?",
                           [q+" (montant par ligne)"])
    if delta<=0 and why:
        return brief("Aucune baisse nette",lines)
    if delta>0:
        lines.append("Baisse nette de "+number(delta)+".")
    drops=sorted(((a-b,str(k),a,b) for k,(a,b) in groups.items() if a>b),reverse=True)
    lines.append(f"{len(drops)} baisses individuelles · cinq principales au maximum.")
    for diff,k,a,b in drops[:5]:
        share=f" · {number(diff*100/delta)} % de la baisse nette" if delta>0 else ""
        lines.append(f"{k} · {number(a)} → {number(b)} (−{number(diff)})"+share)
    offsets=sum(b-a for a,b in groups.values() if b>a)
    if offsets:
        lines.append("Hausses cumulées compensant les baisses · +"+number(offsets)+".")
    lines.append("Une absence sur un mois vaut zéro. Les hausses compensent certaines baisses. Ces écarts ne prouvent pas la cause.")
    return brief("Contributions observées",lines)
