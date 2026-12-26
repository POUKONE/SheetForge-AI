"""Read-only exploration of one approved module. Never execute model-generated code."""
from collections import defaultdict
from statistics import median, quantiles, correlation, StatisticsError, fmean
from math import isfinite, fsum
from pydantic import BaseModel
from ..agents.context_model import Local
from ..agents.provider import AIRefusal, hosted
from .dashboard import month_key
from .names import heading
from .writer import compose


def fmt(n):
    return "—" if n is None else f"{n:,.2f}".rstrip("0").rstrip(".").replace(","," ").replace(".",",")


def valid(x):
    return type(x) in (float,int) and isfinite(x)


def aggregate(values, operation):
    if operation=="count":
        return len(values)
    good=[x for x in values if valid(x)]
    if not good:
        return None
    return fsum(good) if operation=="sum" else fmean(good)


def compare(points, op, start, end):
    grouped=defaultdict(list)
    for _,_,x,_,key,period in points:
        if period in (start,end):
            grouped[key,period].append(x)
    def pair(key, a, b):
        left,right=aggregate(a,op),aggregate(b,op)
        if op!="mean":
            if not a: left=0
            if not b: right=0
        delta=right-left if left is not None and right is not None else None
        return dict(name=key,before=left,after=right,delta=delta,
                    pct=100*delta/left if delta is not None and left>0 else None,
                    share=None,n1=len(a),n2=len(b))
    total=pair("Ensemble",*[ [x for _,_,x,_,_,p in points if p==t] for t in (start,end)])
    items=[]
    complete=op=="count" or all(valid(x) for _,_,x,_,_,p in points if p in (start,end))
    for k in {k for k,_ in grouped}:
        item=pair(k,grouped[k,start],grouped[k,end])
        if op!="mean" and complete and total["delta"] and item["delta"] is not None:
            item["share"]=100*item["delta"]/total["delta"]
        items.append(item)
    items.sort(key=lambda i:(-abs(i["delta"] or 0),i["name"]))
    changes=[i for i in items if i["pct"] is not None and i["n2"]]
    fastest=min(changes,key=lambda i:i["pct"]) if changes else None
    return dict(total=total,items=items[:20],size=len(items),complete=complete,fastest=fastest)


def explore(points, req, op, measure, group, other, date, title=""):
    """title is the readable name of the group. The names returned with the figures stay those of the workbook."""
    values=[x for _,_,x,*_ in points if valid(x)]
    n=len(points)
    stats=None
    flags=[]
    bounds=None
    if values:
        stats=dict(min=min(values),median=median(values),mean=fmean(values),max=max(values))
        if len(values)>=8:
            q1,_,q3=quantiles(values,n=4,method="inclusive")
            span=q3-q1
            if span>0:
                bounds=[q1-1.5*span,q3+1.5*span]
                flags=[dict(id=i,source=s,value=x) for i,s,x,*_ in points
                       if valid(x) and not bounds[0]<=x<=bounds[1]]
                flags.sort(key=lambda f:-abs(f["value"]-stats["median"]))
    pairs=[(x,y) for _,_,x,y,*_ in points if valid(x) and valid(y)]
    coeff=None
    if len(pairs)>=8:
        try:
            r=correlation(*zip(*pairs))
            if isfinite(r): coeff=r
        except StatisticsError:
            pass
    by_group=defaultdict(list)
    periods=defaultdict(list)
    for _,_,x,_,key,p in points:
        by_group[key].append(x)
        if p: periods[p].append(x)
    groups=[dict(name=k,n=len(v),value=aggregate(v,op)) for k,v in by_group.items()]
    groups.sort(key=lambda g:(-g["n"],g["name"]))
    months=sorted(periods)
    start=req.start or (months[-2] if len(months)>1 else "")
    end=req.end or (months[-1] if months else "")
    comp=compare(points,op,start,end) if start in months and end in months and start<end else None
    shown=heading(measure)
    label={"count":"Nombre de fiches","mean":"Moyenne · "+shown,"sum":"Somme · "+shown}[op]
    overall=aggregate([p[2] for p in points],op)
    facts=[f"{label} · {fmt(overall)} sur {n} fiches."]
    questions=[]
    if comp:
        t=comp["total"]
        facts.append(f"De {start} à {end}, {label} passe de {fmt(t['before'])} à {fmt(t['after'])} (écart {fmt(t['delta'])}).")
        leaders=[i for i in comp["items"] if i["share"] is not None and i["share"]>0]
        if leaders and group:
            lead=max(leaders,key=lambda i:i["share"])
            facts.append(f"{lead['name']} représente {fmt(lead['share'])} % de l’écart net.")
        fastest=comp["fastest"]
        if group and fastest and fastest["pct"]<0 and comp["size"]>1 and comp["complete"]:
            facts.append(f'Parmi les groupes présents sur les deux périodes avec un départ positif, la plus forte baisse relative concerne {fastest["name"]} ({fmt(fastest["pct"])} %).')
        questions.append("Les deux périodes couvrent-elles les mêmes entités et la même durée ?")
    if group and groups:
        first=groups[0]
        facts.append(f"{title or heading(group)} · {first['name']} regroupe {first['n']} fiches sur {n} ({fmt(100*first['n']/n)} %).")
        questions.append("Le groupe le plus représenté influence-t-il la lecture du résultat global ?")
    if measure and n>len(values):
        facts.append(f"{shown} · {n-len(values)} valeurs manquantes ou non numériques exclues des calculs numériques.")
        questions.append("Les valeurs absentes sont-elles concentrées dans un seul groupe ?")
    if flags:
        facts.append(f"{len(flags)} valeurs atypiques de {shown} selon la règle interquartile.")
        questions.append("Les valeurs atypiques correspondent-elles à des événements réels ou à une erreur de saisie ?")
    if coeff is not None:
        facts.append(f"Entre {shown} et {heading(other)}, le coefficient de Pearson vaut {fmt(coeff)} sur {len(pairs)} paires.")
        questions.append("Une autre variable pourrait-elle expliquer cette association ?")
    if not questions:
        questions.append("Une ligne représente-t-elle une entité unique ou une observation répétée ?")
    scenario=None
    if req.threshold is not None and measure:
        scenario=dict(above=sum(v>req.threshold for v in values),total=len(values),threshold=req.threshold)
    return dict(label=label,measure=measure,group=group,other=other,date=date,n=n,used=len(values),
                stats=stats,overall=overall,groups=groups[:12] if group else [],groupCount=len(groups),
                months=months,start=start,end=end,comparison=comp,missingDates=sum(not p[-1] for p in points),
                flags=flags[:10],flagCount=len(flags),bounds=bounds,coefficient=coeff,pairs=len(pairs),
                scenario=scenario,facts=facts,questions=questions)


class Reading(BaseModel):
    priority:int
    context:int
    question:int


def about_app(spec,m):
    """Business memo saved with the application, in the shape used by the writer."""
    if not spec or not spec.get("about"):
        return None
    return dict(description=spec["about"],sector="",watch=[],sheets={x["sheet"]:dict(role=x["title"],row=x["grain"]) for x in spec["modules"]},
                columns={m["sheet"]:{f["name"]:dict(meaning=f.get("meaning",""),unit=f.get("unit","")) for f in m["fields"]}})


def interpret(report,spec=None,m=None,points=()):
    try:
        remote=hosted()
    except AIRefusal as exc:
        return dict(selected=None,text=None,notice=str(exc),usage=dict(api_calls=0,total_tokens=0))
    if remote:
        facts=dict(calcul=report["label"],constats=report["facts"],verifications=report["questions"])
        private={p[4] for p in points if len(p[4])>=3}-{"(vide)"}
        text,_,ai=compose("Que faut-il retenir de cette analyse, et que dois-je vérifier en priorité ?",facts,about_app(spec,m),private,
                          [dict(group=g["name"],result=g["value"]) for g in report["groups"] if g.get("value") is not None])
        return dict(selected=None,text=text,notice=ai.diagnostic.get("message"),usage=ai.usage)
    ai=Local()
    result=ai.request(Reading,
        "Choisis par indices à partir de zéro le constat prioritaire, un second constat de contexte et la question de vérification la plus pertinente. Privilégie une variation et sa décomposition. Ne déduis pas de cause.",
        {"constats":[f[:220] for f in report["facts"]],"questions":report["questions"]},100)
    selected=None
    if result and all(0<=idx<len(report["facts"]) for idx in (result.priority,result.context)) and 0<=result.question<len(report["questions"]):
        selected=dict(facts=list(dict.fromkeys(report["facts"][idx] for idx in (result.priority,result.context))),
                      question=report["questions"][result.question])
    return dict(selected=selected,text=None,notice=None,usage=ai.usage)
