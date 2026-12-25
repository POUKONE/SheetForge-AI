"""Cross-sheet purpose and observed grain. Never infer a unique key from a mere label."""
from collections import Counter
from datetime import date, datetime
import re
from .semantic import tokens


def canonical_date(value):
    if isinstance(value, datetime):
        return ("instant", value.isoformat()) if value.time() != datetime.min.time() else ("jour",value.date().isoformat())
    if isinstance(value,date):
        return ("jour",value.isoformat())
    for fmt in ("%Y-%m","%Y-%m-%d","%d/%m/%Y"):
        try:
            d=datetime.strptime(str(value),fmt)
            return ("mois",d.strftime("%Y-%m")) if fmt=="%Y-%m" else ("jour",d.date().isoformat())
        except ValueError:
            pass
    return None


def grain(name,frame,cols,edges):
    links=[e for e in edges if e["sheet"]==name and e["status"]=="verified"]
    references=list(dict.fromkeys([e["key"] for e in links]+[c for c,d in cols.items() if d["role"]=="référence"]))
    keys=[c for c,d in cols.items() if d["role"]=="clé" and c not in references]
    dates=[c for c,d in cols.items() if d["role"]=="date"]
    indicators=[c for c,d in cols.items() if d["role"]=="mesure"]
    dimensions=[c for c,d in cols.items() if d["role"]=="dimension"]
    unit=dict(keys=keys,references=references,dates=dates,measures=indicators,dimensions=dimensions,
              fields=[],distinct=0,incomplete=0,repeated=0,unique=False,precision="",examples=[])
    n=len(frame)
    if not n:
        unit["description"]="Aucune ligne de données."
        return unit
    fields=[]
    if len(references) in (1,2,3) and len(dates)<=1:
        fields=references+dates
    elif keys:
        fields=keys[:1]
    if not fields:
        unit["description"]="Unité à confirmer. "+("Plusieurs dates possibles · "+", ".join(dates) if len(dates)>1 else "Aucune clé simple fiable détectée.")
        return unit
    unit["fields"]=fields
    counts=Counter()
    first={}
    precision=set()
    for i,values in enumerate(frame[fields].itertuples(index=False,name=None)):
        key=[]
        for c,v in zip(fields,values):
            if v is None or not str(v).strip() or str(v).startswith("="):
                break
            if c in dates:
                v=canonical_date(v)
                if v is None:
                    break
                precision.add(v[0])
            key.append(v)
        if len(key)!=len(fields):
            unit["incomplete"]+=1
            continue
        key=tuple(key)
        line=frame.attrs["excel_rows"][i]
        if counts[key]==1 and len(unit["examples"])<3:
            unit["examples"].append([first[key],line])
        first.setdefault(key,line)
        counts[key]+=1
    unit["precision"]=next(iter(precision)) if len(precision)==1 else ""
    unit["distinct"]=len(counts)
    unit["repeated"]=sum(v-1 for v in counts.values())
    unit["unique"]=len(counts)==n and len(precision)<=1
    label=" + ".join(fields)
    if not unit["unique"]:
        text=f"{label} ne permet pas de confirmer une ligne unique. "
        text+=f"{len(counts)} combinaisons complètes distinctes sur {n} lignes, {unit['repeated']} répétitions et {unit['incomplete']} lignes incomplètes ou invalides."
        if len(precision)>1:
            text+=" Plusieurs précisions temporelles coexistent."
        if keys:
            text+=" Clé individuelle candidate · "+", ".join(keys)+"."
        if unit["examples"]:
            text+=" Vérifie les lignes Excel "+" et ".join(map(str,unit["examples"][0]))+"."
    elif references and dates and fields==references+dates:
        entity=", ".join(e["parent"] for e in links) or ", ".join(references)
        period={"mois":"mois","jour":"jour","instant":"horodatage"}.get(unit["precision"],"date")
        if len(links)==1 and len(references)==1:
            entity=tokens(links[0]["parent"])
        text=f"Une observation par {entity} et par {period}."
        if indicators:
            text+=" Mesures · "+", ".join(indicators[:5])+"."
    elif references and fields==references:
        text="Une observation par "+label+"."
    else:
        text=f"Une fiche par valeur de {label}."
    if unit["unique"]:
        text+=f" La combinaison {label} distingue les {n} lignes observées." if len(fields)>1 else f" {label} distingue les {n} lignes observées."
    unit["description"]=text
    return unit


def overview(tables,edges):
    candidates=[]
    for n,t in tables.items():
        g=t["unit"]
        if not g["measures"]:
            continue
        refs=[e["parent"] for e in edges if e["sheet"]==n and e["status"]=="verified"]
        score=(bool(g["dates"]),bool(refs),len(refs),t["rows"])
        axis=refs or g["references"] or [n]
        metrics=", ".join(g["measures"][:3])
        period={"mois":" mensuel","jour":" journalier"}.get(g["precision"],"")
        axes=", ".join(tokens(x) for x in axis)
        title=f"Suivi{period} par {axes} · {metrics}"
        candidates.append((score,n,title))
    candidates.sort(key=lambda x:x[0],reverse=True)
    names=[x[1] for x in candidates]
    basis=[x[2] for x in candidates]
    if not basis:
        basis=["Feuilles disponibles · "+", ".join(tables)]
    # Only use a single focus when all other measurement sheets are connected.
    connected=set(names[:1])
    for _ in tables:
        for x in edges:
            pair={x["sheet"],x["parent"]}
            if x["status"]=="verified" and pair & connected:
                connected.update(pair)
    mixed=bool(set(names)-connected)
    return dict(title="Plusieurs activités possibles" if mixed else basis[0],basis=basis,
                focus=names[0] if names and not mixed else None,mixed=mixed,model_title=None)


def accept_title(summary,tables,title):
    if not title or summary["mixed"] or not summary["focus"]:
        return
    words=tokens(title).split()
    if not 3<=len(words)<=22 or re.search(r"[<>\n]",title):
        return
    # Require an anchor in observed measures, including morphological variants.
    metrics=tables[summary["focus"]]["unit"]["measures"]
    if any((w==m or (len(m)>=5 and w.startswith(m[:5]))) for c in metrics
           for m in tokens(c).split() if len(m)>=2 for w in words):
        summary["model_title"]=title


def answer(report,message,preferred=None):
    q=tokens(message)
    summary=report["context"]
    row=bool(re.search(r"\b(ligne|enregistrement|granularite|unite d observation|cle unique|identifie une|site id seul)\b",q))
    domain=bool(re.search(r"\b(domaine|metier|contexte global|activite|de quoi parle|a quoi sert|finalite|objectif du classeur)\b",q))
    if not (row or domain):
        return None
    if row and not re.search(r"represent|correspond|signifi|granularite|unite d observation|identifi|unique|suffit|decrit|contient une|c est quoi une|qu est ce qu une",q):
        return None
    if not row and not re.search(r"quel|explique|de quoi parle|a quoi sert|identifie|decris|presente|comprend|resume|contexte global|^domaine|^metier",q):
        return None
    if re.search(r"\b(combien|somme|moyenne|liste|modifie|supprime|simule|total)\b",q):
        return None
    lines=[]
    if domain:
        if summary["model_title"]:
            lines.append("Hypothèse de l’IA · "+summary["model_title"])
        lines.append("Lecture des données · "+summary["title"])
        if summary["mixed"]:
            lines.extend(summary["basis"])
        lines.extend(x["label"] for x in report["links"] if x["status"]=="verified")
    names=[n for n in report["tables"] if " "+tokens(n)+" " in " "+q+" "]
    mentioned=[n for n,t in report["tables"].items() if any(
        len(tokens(c).split())>1 and " "+tokens(c)+" " in " "+q+" " for c in t["columns"])]
    if mentioned:
        names=mentioned
    if not names and preferred in report["tables"]:
        names=[preferred]
    for n in (names if row and names else report["tables"]):
        t=report["tables"][n]
        g=t["unit"]
        lines.append(n+" · "+g["description"])
        for c in g["references"]:
            info=t["columns"][c]
            suffix=" Cette colonne seule ne distingue pas les lignes." if info["distinct"]<t["rows"] else ""
            lines.append(f"{n}.{c} · {info['distinct']} valeurs distinctes sur {t['rows']} lignes."+suffix)
    return lines
