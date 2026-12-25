"""Read-only analytical plans over validated dimensions; no generated code."""
import re
from datetime import datetime,date
from statistics import mean
from typing import Literal
import pandas as pd
from pydantic import Field
from ..agents.context_model import Strict,Local,Commentary
from .dialogue import norm,number
from .semantic import has,tokens
from .vocabulary import forms
from .records import brief,WRITE
from .measures import MissingMeasure,check_study
from .periods import parse as read_periods,shown


class Study(Strict):
    operation: Literal["compare","trend","contributions","outliers","correlation","scenario","clarify"]
    sheet: str
    measure: str
    other: str=""
    group: str=""
    time: str=""
    aggregate: Literal["sum","mean"]="sum"
    where: dict[str,str]=Field(default_factory=dict,max_length=4)
    threshold: float|None=None
    operator: Literal["<","<=",">",">="]=">"


GUIDE="""Plan d’analyse en lecture seule. Utilise les noms exacts fournis. sheet contient measure.
compare = comparer des groupes selon group, trend = tendance mensuelle selon time,
contributions = variation d'une somme par group entre deux mois de time,
outliers = anomalies d'une mesure, correlation = deux mesures measure et other,
scenario = simulation d'un seuil numérique explicite avec operator et threshold.
where contient exclusivement les égalités explicitement demandées, jamais une date.
Recopie les filtres du plan précédent uniquement pour une relance. aggregate mean pour moyenne.
Ne jamais additionner des identifiants. Si ambigu, operation clarify. Aucune invention."""
MONTHS="janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre".split()


def period(v):
    if isinstance(v,date):
        return v.strftime("%Y-%m")
    for fmt in ("%Y-%m","%Y-%m-%d","%d/%m/%Y"):
        try:
            return datetime.strptime(str(v),fmt).strftime("%Y-%m")
        except ValueError:
            pass
    return ""


def intent(q):
    for pattern,kind in [
        (r"correl|relation entre|lien entre|associe.* a |varient.*ensemble|depend.* de ","correlation"),
        (r"simul|que se passerait|si le seuil|scenario","scenario"),
        (r"contribution|decompos|pourquoi.*(augmen|diminu|baiss|hausse|chut|evol|mont|recul)|explique.*(ecart|baiss|hausse|variation)","contributions"),
        (r"tendance|evolution|evolu|au fil du temps|par mois|mensuel|trajectoire|de mois en mois","trend"),
        (r"anomal|atypique|aberrant|inhabituel|outlier|sortent du lot|hors norme|valeurs? suspect","outliers"),
        (r"compar|population|ecart entre|difference entre|distingue les","compare")]:
        if re.search(pattern,norm(q)):
            return kind
    return None


def dimensions(report,n):
    t=report["tables"][n]
    result={c:None for c,d in t["columns"].items() if d["role"] in ("dimension","référence","clé")}
    candidates={}
    for link in report["links"]:
        if link["sheet"]!=n or link["status"]!="verified":
            continue
        for c,d in report["tables"][link["parent"]]["columns"].items():
            if d["role"]=="dimension" and c not in t["columns"]:
                candidates.setdefault(c,[]).append(link)
    result.update({k:v[0] for k,v in candidates.items() if len(v)==1})
    return result


def describe(report):
    result={}
    for n,t in report["tables"].items():
        cols=t["columns"]
        r=t["reading"] or {}
        result[n]={"measures":[c for c,d in cols.items() if d["role"]=="mesure"],
                   "dates":[c for c,d in cols.items() if d["role"]=="date"],
                   "groups":list(dimensions(report,n)),
                   "hypothesis":[r.get(k) for k in ("domain","entity")],
                   "grain":t.get("unit",{}).get("description","")[:190],
                   "examples":{c:d["examples"] for c,d in cols.items() if d.get("examples") and d["role"]=="dimension"}}
    return result


def mentions(text,c):
    name=tokens(c)
    return any(has(text,v) for v in forms(name) if v!="moyenne" or name=="moyenne") or (len(name.split())>1 and len(name.split()[0])>=5 and
                             has(text,name.split()[0]) and name.split()[0] not in ("nombre","valeur","moyenne"))


def eligible(q,report,previous):
    if WRITE.search(norm(q)) and not re.search("simul|scenario",norm(q)):
        return False
    if previous and re.match(r"^(et |pour |par |meme |plutot |explique |pourquoi )",norm(q)):
        return True
    kind=intent(q)
    if not kind and re.search(r"explique|quels facteurs|comment se comporte|que revelent|comment varie|quelles disparites|mettre en perspective|je voudrais comprendre",norm(q)) and any(
            mentions(tokens(q),c) for s in describe(report).values() for c in s["measures"]):
        return True
    if not kind or re.search(r"\b(sa|ses|son|lui|fiche|compare-le|compare-la)\b",norm(q)):
        return False
    if kind in ("compare","outliers") and not any(
            mentions(tokens(q),c) for s in describe(report).values() for c in s["measures"]):
        return False
    return True


def propose(ai,options,prompt,issues=None):
    """Constrain names to the workbook. Python independently checks the selected operation."""
    schema=Study.model_json_schema()
    props=schema["properties"]
    facts={n:o for n,o in options.items() if o["measures"]}
    if not facts:
        return None
    props["sheet"]["enum"]=list(facts)
    for field,key in (("measure","measures"),("other","measures"),("group","groups"),("time","dates")):
        names=sorted({x for o in facts.values() for x in o[key]})
        if len(names)<=120:
            props[field]["enum"]=[""]+names
    schema["required"]=["operation","sheet","measure","group","time","aggregate","other"]
    # The current contribution engine decomposes additive totals only.
    additive = prompt.get("intent_hint") == "contributions"
    if additive:
        props["aggregate"] = {"type":"string", "enum":["sum"]}
    guide=GUIDE+"""
Choisis la feuille où se trouvent les mesures numériques, même si le groupe
vient d'une autre feuille via un lien. Les groupes accessibles sont déjà listés.
Pour expliquer une baisse ou hausse PAR catégorie, utilise contributions avec
measure, group, time et sum. Une simple tendance ne décompose pas l'écart.
Sans deuxième mesure, other doit être la chaîne vide. Si aucun filtre,
omets where. Ne traite jamais un nom de colonne comme une valeur de filtre.
Si une intention est suggérée, vérifie-la à partir de la question."""
    if additive:
        guide+=' La variation se décompose en écarts de totaux. Seul aggregate="sum" est admis.'
    if issues:
        guide+=" Corrige uniquement après avoir revérifié la question. Champs en désaccord avec le contrôle local : "+", ".join(issues)
    return ai.request(Study,guide,prompt,fmt=schema)


def differences(plan,guess):
    if not guess:
        return ["absent"]
    keys=["sheet","operation","measure","group","time","other","where"]
    if plan.operation in ("compare","trend","contributions"):
        keys.append("aggregate")
    if plan.operation=="scenario":
        keys.extend(["operator","threshold"])
    return [k for k in keys if getattr(guess,k)!=getattr(plan,k)]


def metric_plan(question,report,previous,preferred,ai,use_ai,sheets=None):
    text=tokens(question)
    options=describe(report)
    follow=previous is not None and re.match(r"^(et |pour |par |meme |plutot |explique |pourquoi )",norm(question))
    old=previous if follow else None
    kind=intent(question) or (old.operation if old else None)
    if old and re.search(r"\bpar\b",text) and kind=="trend" and "par mois" not in text:
        kind="contributions"
    avg=bool(re.search(r"\b(moyen(?:ne)?s?|average|mean)\b",text)) or bool(
        old and old.aggregate=="mean" and not re.search(r"\b(somme|total)\b",text))
    if kind=="contributions" and avg:
        raise ValueError("Une moyenne ne se décompose pas comme une somme. Demande une tendance moyenne ou une contribution au total.")
    prompt={"question":question,"workbook":options,"previous":old.model_dump() if old else None}
    prompt["intent_hint"]=kind
    summary=report.get("context",{})
    prompt["workbook_purpose"]=summary.get("model_title") or summary.get("title")
    prompt["links"]=[x["label"] for x in report["links"] if x["status"]=="verified"][:12]
    about={n:f.attrs["business"] for n,f in (sheets or {}).items() if "business" in f.attrs}
    if about:
        prompt["business"]={n:dict(role=b["role"],one_row=b["row"],meanings=b["meanings"]) for n,b in about.items()}
    guess=propose(ai,options,prompt) if use_ai else None
    if not kind:
        if not guess or guess.operation in ("scenario","clarify"):
            raise ValueError("Veux-tu comparer des groupes, étudier une tendance ou rechercher des valeurs atypiques ?")
        kind=guess.operation
        if kind=="contributions":
            if avg or guess.aggregate=="mean":
                raise ValueError("Précise si la variation porte sur une moyenne ou sur un total.")
            prompt["intent_hint"]=kind
    explicit={n:[m for m in o["measures"] if mentions(text,m)] for n,o in options.items()}
    if not any(explicit.values()) and (has(text,"ca") or has(text,"chiffre d affaire")):
        for name,o in options.items():
            explicit[name]=[m for m in o["measures"] if tokens(m) in ("montant","montant ligne","amount")]
    names=[n for n,ms in explicit.items() if ms]
    if not names:
        names=[n for n,o in options.items() if o["measures"]]
    if kind in ("trend","contributions"):
        names=[n for n in names if options[n]["dates"]]
    if preferred in names:
        n=preferred
    elif old and old.sheet in names:
        n=old.sheet
    elif len(names)==1:
        n=names[0]
    elif guess and guess.sheet in names and mentions(text,guess.sheet):
        n=guess.sheet
    else:
        raise ValueError("Précise une feuille et une mesure parmi "+", ".join(names or options)+".")
    o=options[n]
    valid=guess and guess.operation==kind and guess.sheet==n and guess.measure in o["measures"]
    ms=explicit[n]
    if not ms and kind!="correlation" and not old and not valid and len(o["measures"])==1:
        if re.search(r"\b(salaire|montant|age|budget|ca|note|quantite|temperature|duree|prix|revenu|population|marge|cout)\b",text):
            raise ValueError(f"Je ne retrouve pas la mesure demandée. Mesure disponible dans {n} · "+o["measures"][0])
    if kind=="correlation":
        if len(ms)!=2:
            if old and old.sheet==n and old.operation=="correlation" and old.other in o["measures"] and old.measure in o["measures"] and not ms:
                ms=[old.measure,old.other]
            elif valid and guess.other in o["measures"] and guess.other!=guess.measure and set(ms)<={guess.measure,guess.other}:
                ms=[guess.measure,guess.other]
            else:
                raise ValueError("Quelles sont les deux mesures à rapprocher ? "+", ".join(o["measures"]))
    elif len(ms)>1:
        raise ValueError("Quelle mesure analyser ? "+", ".join(ms))
    if ms:
        m=ms[0]
    elif old and old.sheet==n:
        m=old.measure
    elif len(o["measures"])==1:
        m=o["measures"][0]
    elif valid and guess.operation!="clarify":
        m=guess.measure
    else:
        raise ValueError("Quelle mesure analyser dans "+n+" ? "+", ".join(o["measures"]))
    if m not in o["measures"]:
        raise ValueError("Mesure absente ou non numérique.")
    g=dt=""
    if kind in ("compare","contributions"):
        listed=[c for c in o["groups"] if has(text,tokens(c))]
        marked=[c for c in listed if re.search(r"\b(par|selon|entre|by) (?:les |la |le )?"+re.escape(tokens(c))+r"\b",text)]
        candidates=marked or listed
        if len(candidates)==1:
            g=candidates[0]
        elif not candidates and old and old.sheet==n and old.group:
            g=old.group
        elif not candidates and valid and guess.group in o["groups"]:
            g=guess.group
        elif not candidates and kind=="contributions" and not re.search(r"\bpar (?!mois)",text):
            available=[c for c in o["groups"] if report["tables"][n]["columns"].get(c,{}).get("role")=="dimension"
                       and not any(has(text,tokens(v)) for v in o["examples"].get(c,[]))]
            if not available:
                raise ValueError("Quelle dimension utiliser ? "+", ".join(o["groups"]))
            g=available[0]
        elif not candidates and len(o["groups"])==1 and not has(text,"par"):
            g=o["groups"][0]
        else:
            raise ValueError("Selon quelle dimension comparer les lignes ? "+", ".join(o["groups"]))
    if kind in ("trend","contributions"):
        dates=[d for d in o["dates"] if has(text,tokens(d))] or o["dates"]
        if len(dates)!=1:
            raise ValueError("Indique une seule colonne de dates. "+", ".join(dates))
        dt=dates[0]
    # A measure taken from the model or by default must still be the one requested.
    if sheets and (len(explicit[n])<2 if kind=="correlation" else not explicit[n]) and not (old and old.sheet==n and old.measure==m):
        check_study(question,sheets,n,ms if kind=="correlation" else [m],[c for c in (g,dt) if c])
    if valid and not avg and guess.aggregate=="mean" and not re.search(r"somme|total",text) and not old and kind in ("compare","trend"):
        avg=True
    p=Study(operation=kind,sheet=n,measure=m,group=g,time=dt,other=ms[1] if kind=="correlation" else "",
            aggregate="mean" if avg else "sum",where=old.where if old and old.sheet==n and "sans filtre" not in text else {})
    if kind=="scenario":
        match=re.search(r"(>=|<=|>|<|superieur(?:e)? a|inferieur(?:e)? a|au moins|au plus|plus de|moins de)\s*(-?\d+(?:[.,]\d+)?)",norm(question))
        if not match or "%" in question or len(re.findall(r"(?:>=|<=|>|<|superieur(?:e)? a|inferieur(?:e)? a|au moins|au plus|plus de|moins de)\s*-?\d+",norm(question)))!=1:
            raise ValueError(f"Indique un seuil en valeur absolue, par exemple « Simule {m} > 15 ».")
        p.operator={"au moins":">=","au plus":"<="}.get(match[1],match[1] if match[1][0] in "<>" else ("<" if match[1].startswith(("inf","moins")) else ">"))
        p.threshold=float(match[2].replace(",","."))
    # Qwen never supplies executable expressions or an unverified threshold.
    return Study.model_validate(p.model_dump()),guess,prompt


def filter_rows(sheets,p,report,question,guess):
    f=sheets[p.sheet]
    frame=f.copy(deep=False)
    dims=dimensions(report,p.sheet)
    sources=[]
    text=tokens(question)
    if p.operation not in ("trend","contributions") and any(read_periods(question)):
        raise ValueError("Ce calcul ne filtre pas encore une période isolée. Utilise une tendance mensuelle pour analyser les périodes.")
    if re.search(r"\b(hors|sauf|depuis|exclure|avant|apres|trimestre|semaine|hier|annee|forecast)\b",text):
        raise ValueError("Ce filtre est ambigu. Précise une catégorie ou deux mois au format AAAA-MM.")
    if p.operation!="scenario" and re.search(r"[<>]|\b(plus de|moins de|superieur|inferieur)\b",norm(question)):
        raise ValueError("Pour un seuil, utilise une simulation avec un opérateur explicite.")
    found={}
    picked=None
    for c,link in dims.items():
        if link:
            parent=sheets[link["parent"]]
            frame[c]=f[link["key"]].map(dict(zip(parent[link["target"]],parent[c])))
        if c==p.group and link:
            sources.append(link["label"])
        series=frame[c]
        if series.nunique()>300 and not has(text,tokens(c)):
            continue
        hits=[str(v) for v in series.dropna().unique() if isinstance(v,str) and 2<len(v)<70
              and tokens(v) not in ("sur","les","est","par","des","une","avec","pour","entre","total","moyenne")
              and has(text,tokens(v)) and not has(tokens(c),tokens(v))]
        if len(hits)>1:
            # « Compare le Nord et le Sud » names the groups instead of the column.
            if p.operation=="compare" and not picked and (p.group==c or not has(text,tokens(p.group))):
                picked=c,hits
                continue
            raise ValueError("Plusieurs valeurs pour "+c+". Demande une comparaison par "+c+" ou un filtre unique.")
        if hits:
            found[c]=hits[0]
    if p.operation=="contributions" and p.group in found and not has(text,tokens(p.group)):
        others=[c for c in dims if c not in found and 1<frame[c].nunique()<=100 and not re.search(r"\b(id|code|nom|prenom)\b",tokens(c))]
        if not others:
            raise ValueError("Quel autre axe utiliser pour la décomposition ?")
        p.group=others[0]
        if dims[p.group]:
            sources.append(dims[p.group]["label"])
    if len(set(found.values()))<len(found):
        raise ValueError("Une valeur appartient à plusieurs colonnes. Précise la dimension.")
    if guess and guess.sheet==p.sheet and guess.operation==p.operation and guess.measure==p.measure:
        for c,v in guess.where.items():
            if c in dims and not (picked and c==picked[0]) and has(text,tokens(v)) and len(tokens(v))>=2:
                found[c]=v
    p.where.update(found)
    if len(p.where)>4 or (" sans " in " "+text+" " and "sans filtre" not in text):
        raise ValueError("Simplifie les filtres demandés.")
    if re.search(r"\b(?:à|chez|pour la ville de)\s+[a-zA-ZÀ-ÿ]",question.lower()) and not found and p.operation!="scenario" and not any(has(text,v) for v in MONTHS):
        raise ValueError("Je ne retrouve pas la catégorie demandée. Précise la colonne et la valeur.")
    for c,v in p.where.items():
        if c not in dims:
            raise ValueError("Filtre introuvable.")
        if dims[c]:
            sources.append(dims[c]["label"])
        frame=frame.loc[frame[c].map(lambda x:norm(x)==norm(v))]
        sources.append(f"{c} = {v}")
    if picked:
        p.group,kept=picked
        frame=frame.loc[frame[p.group].isin(kept)]
        if dims[p.group]:
            sources.append(dims[p.group]["label"])
        sources.append(p.group+" · "+", ".join(kept))
    if frame.empty:
        raise ValueError("Aucune ligne ne correspond aux filtres.")
    return frame,list(dict.fromkeys(sources))


def calculate(f,p,q,previous):
    m=p.measure
    cols=[m]+([p.other] if p.other else [])
    excluded=set().union(*(f.attrs.get("fallback_rows",{}).get(c,set()) for c in cols))
    x=f.dropna(subset=cols)
    replacement=[i for i in x.index if f.attrs["excel_rows"][i] in excluded]
    if replacement:
        x=x.drop(index=replacement)
    if x.empty:
        raise ValueError("Aucune valeur numérique complète.")
    values=x[m].astype(float)
    notes=[f"{len(x)} lignes utilisées sur {len(f)} après filtrage · {len(f)-len(x)} incomplètes exclues."]
    if replacement:
        notes.append(f"Dont {len(replacement)} zéros de remplacement exclus, faute de valeurs sources. Les vrais zéros sont conservés.")
    lines=[]
    agg=p.aggregate
    title="Moyenne" if agg=="mean" else "Somme"
    if p.operation in ("trend","contributions","compare") and p.aggregate=="sum":
        repeated=[c for c in f if tokens(c) in ("commande","numero commande","id commande","order id")
                  and f[c].duplicated().any()]
        if repeated and tokens(m) in ("ca","montant","amount") and "montant par ligne" not in tokens(q):
            raise ValueError("Des commandes occupent plusieurs lignes. Vérifie la granularité puis précise « montant par ligne » si les valeurs sont additives.")
    if p.operation=="correlation":
        y=x[p.other].astype(float)
        if len(x)<3 or min(values.nunique(),y.nunique())<2:
            raise ValueError("Il faut au moins trois paires complètes et deux mesures non constantes.")
        r=values.corr(y)
        lines=[f"Sur {len(x)} paires, la corrélation de Pearson entre {m} et {p.other} est de {r:.4f}.",
               "Une association linéaire ne prouve aucune causalité. Vérifie les valeurs extrêmes et les sous-groupes."]
    elif p.operation=="outliers":
        if len(x)<5:
            raise ValueError("Il faut au moins cinq valeurs pour ce contrôle.")
        a,b=values.quantile([.25,.75])
        lo,hi=a-1.5*(b-a),b+1.5*(b-a)
        unusual=values[(values<lo)|(values>hi)]
        lines=[f"{len(unusual)} valeurs atypiques de {m} hors de [{number(lo)} ; {number(hi)}] selon la règle de Tukey (1,5 × écart interquartile)."]
        lines.extend(f"{p.sheet} · ligne {f.attrs['excel_rows'][i]} · {number(v)}" for i,v in unusual.head(8).items())
        notes.append("Huit exemples maximum. Un écart statistique peut être légitime.")
    elif p.operation=="scenario":
        import operator
        test={">":operator.gt,">=":operator.ge,"<":operator.lt,"<=":operator.le}[p.operator]
        hit=values[test(values,p.threshold)]
        lines=[f"Si {m} {p.operator} {p.threshold:g}, {len(hit)} lignes sur {len(x)} vérifient la condition ({number(100*len(hit)/len(x))} %)."]
        lines.append("Exemples de lignes Excel · "+", ".join(str(f.attrs["excel_rows"][i]) for i in hit.index[:8]) if len(hit) else "Aucune ligne concernée.")
        notes.append("Simulation en lecture seule. Vérifie le seuil avant toute modification.")
    elif p.operation=="compare":
        groups=values.groupby(x[p.group],dropna=False,sort=False).agg(["sum","mean","count"]).sort_values(agg,ascending=False)
        lines=[f"{title} de {m} par {p.group} · {len(groups)} groupes."]
        if len(groups)>1:
            diff=groups[agg].iloc[0]-groups[agg].iloc[-1]
            lines.append(f"La {title.lower()} de {m} est la plus élevée pour {groups.index[0]} et la plus basse pour {groups.index[-1]}. L’écart atteint {number(diff)}." if diff else "Les groupes ont la même valeur pour cette mesure.")
        lines.extend(f"{k} · {number(row[agg])} sur {int(row['count'])} lignes." for k,row in groups.head(10).iterrows())
        notes.append("Dix premiers groupes affichés. Vérifie les effectifs avant d’interpréter l’écart.")
    else:
        periods=x[p.time].map(period)
        dates=sorted(periods.unique())
        if "" in dates or len(dates)<2:
            raise ValueError("Deux mois distincts avec des dates lisibles sont nécessaires.")
        named,_=read_periods(q)
        selected=[]
        for wanted in named:
            if wanted.month:
                months=[v for v in dates if int(v[-2:])==wanted.month and wanted.year in (None,int(v[:4]))]
                selected.extend(months or [shown(wanted)])
        if named or re.search(r"\b\d{4}\b",q):
            if len(set(selected))!=2 or not set(selected)<=set(dates):
                raise ValueError("Précise deux mois disponibles · "+", ".join(dates[-12:]))
            left,right=sorted(selected)
        elif previous and previous.get("months") and previous["plan"]["sheet"]==p.sheet and set(previous["months"])<=set(dates):
            left,right=previous["months"]
        else:
            left,right=dates[-2:] if p.operation=="contributions" else (dates[0],dates[-1])
        totals=values.groupby(periods).agg(agg).sort_index().loc[left:right]
        delta=totals[right]-totals[left]
        lines=[f"De {left} à {right}, la {title.lower()} de {m} "+("augmente" if delta>0 else "diminue" if delta<0 else "reste stable")+f" ({number(totals[left])} → {number(totals[right])}, variation {number(delta)})."]
        notes.append("Les mois peuvent être incomplets. Une variation ne prouve pas sa cause.")
        if p.operation=="trend":
            lines.extend(f"{k} · {number(v)}" for k,v in totals.tail(12).items())
            notes.append("Douze derniers mois observés au maximum, sans compléter les mois absents.")
        else:
            if ("baisse" in norm(q) and delta>=0) or ("hausse" in norm(q) and delta<=0):
                lines.append("Les données ne confirment pas le sens de variation supposé.")
            groups=values.groupby([x[p.group],periods],dropna=False,sort=False).sum().unstack(fill_value=0)
            diffs=groups[right]-groups[left]
            lines.append(f"Par {p.group} · hausses {number(diffs[diffs>0].sum())}, baisses {number(diffs[diffs<0].sum())}.")
            aligned=diffs[diffs*delta>0]
            if len(aligned):
                k=aligned.abs().idxmax() if not aligned.index.isna().any() else None
                if k is not None:
                    lines.append(f"{k} contribue le plus au mouvement observé avec une variation de {number(aligned[k])} sur {number(delta)} au total.")
            for k,v in diffs.loc[diffs.abs().sort_values(ascending=False).index].head(7).items():
                lines.append(f"{k} · {number(v)}"+(f" ({number(100*v/delta)} % de l’écart net)" if delta else ""))
            notes.append("Sept écarts absolus principaux. Groupe absent compté à zéro. Les compensations peuvent donner des parts négatives ou supérieures à 100 %.")
        return lines,notes,[left,right]
    return lines,notes,[]


def investigate(sheets,report,q,preferred,previous,use_ai=True):
    ai=Local()
    try:
        if previous and not re.match(r"^(et |pour |par |meme |plutot |explique |pourquoi )",norm(q)):
            previous=None
        old=Study.model_validate(previous["plan"]) if previous else None
        p,guess,prompt=metric_plan(q,report,old,preferred,ai,use_ai,sheets)
        f,sources=filter_rows(sheets,p,report,q,guess)
        lines,notes,months=calculate(f,p,q,previous)
        attempts=[]
        if guess:
            mismatch=differences(p,guess)
            attempts.append({"proposal":guess.model_dump(),"differences":mismatch})
            if mismatch and guess.operation!="clarify" and ai.name=="Qwen":
                revised=propose(ai,prompt["workbook"],prompt,mismatch)
                if revised:
                    guess=revised
                    attempts.append({"proposal":guess.model_dump(),"differences":differences(p,guess)})
        explanation=None
        # A hosted model writes the whole reply afterwards, see writer.speak.
        if use_ai and guess and ai.name=="Qwen":
            explanation=ai.request(Commentary,
                "Interprète les observations vérifiées. Sélectionne par index à partir de zéro la conclusion "
                "puis ses preuves. Propose uniquement une question de vérification, sans chiffre, action, affirmation ni causalité.",
                {"question":q,"verified_plan":p.model_dump(),
                 "observations":[{"index":i,"text":v} for i,v in enumerate(lines[:10])]},220)
        accepted=bool(explanation and 0<=explanation.lead<min(10,len(lines)))
        if accepted:
            indices=list(dict.fromkeys([explanation.lead]+explanation.evidence+list(range(len(lines)))))
            lines=[lines[i] for i in indices if 0<=i<len(lines)]
            check=explanation.check.strip()
            if re.fullmatch(r"(?:Les |La |Le |Est-ce |Y a-t-il |Quels? |Quelles? |Avez-vous |Peut-on )[^\d<>?!:;\n]+\?",check):
                notes.append(f"À vérifier avec {ai.name} · "+check)
        a=brief("Analyse · "+p.sheet,lines+notes+sources)
        concordant=not differences(p,guess)
        a["study"]={"plan":p.model_dump(),"months":months,
                    "interpreted":accepted,
                    "origin":ai.name+" + validation Python" if concordant else "Python",
                    "model_plan":guess.model_dump() if guess else None}
        a["diagnostic"]={"attempts":attempts,"calls":ai.trace,
                         "interpretation":"observations sélectionnées" if accepted else
                         "indice hors limites" if explanation else "réponse absente ou invalide"}
        a["requires_human_review"]=p.operation=="scenario"
    except (ValueError,TypeError,KeyError,IndexError,ArithmeticError) as exc:
        reason=str(exc) if isinstance(exc,MissingMeasure) or type(exc) is ValueError and len(str(exc))<340 else "Quelle feuille, mesure et dimension veux-tu comparer ?"
        a=brief("Précisons l’analyse",[reason],kind="clarify")
    if ai.issue:
        a["overview"].append(ai.issue)
    a["usage"]=ai.usage
    return a
