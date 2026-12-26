"""Workbook evidence, scoped by content and header choice. No sector dictionary."""
import hashlib
import json
import re
import threading
import time
from collections import Counter
from datetime import date
from openpyxl.utils import get_column_letter
from ..agents.context_model import Local, Discovery
from .records import safe, identity, numeric
from .semantic import tokens
from .formula_extractor import parse_conditional_formula
from .excel_reader import read_excel_file
from .catalog import catalog
from . import business
from .workbook_context import grain, overview, accept_title

MASK=re.compile(r"\b(nom|prenom|name|email|telephone|phone|adresse|address|mobile|birth|naissance|commentaire|texte|description|note libre|contact|patient|client|personne)\b")
MARKERS=set("id identifiant identifier code numero num ref reference matricule cle key".split())


def signature(c):
    words=tokens(re.sub(r"(?<=[a-z])(?=[A-Z])"," ",c)).split()
    if not MARKERS.intersection(words):
        return None
    return " ".join(w for w in words if w not in MARKERS and w not in ("du","de","la")) or tokens(c)


def roles(f):
    result={}
    for c in f:
        if not safe(c):
            continue
        x=f[c].dropna()
        distinct=int(x.nunique())
        role="dimension"
        info={"n":len(x),"distinct":distinct}
        if identity(c) or signature(c):
            role="clé" if distinct==len(f) and len(f) else "référence"
        elif len(x) and all(isinstance(v,date) or re.fullmatch(r"\d{4}-\d{2}(-\d{2})?|\d{2}/\d{2}/\d{4}",str(v)) for v in x):
            role="date"
        elif len(x) and all(numeric(v) for v in x):
            role="mesure"
            info["range"]=[float(x.min()),float(x.max())]
            info["examples"]=[float(x.median())]
        elif not MASK.search(tokens(c)) and 0<distinct<=40:
            info["examples"]=[str(v) for v,k in x.value_counts().items() if k>=2 and
                              re.fullmatch(r"[^\d@/=:<>\n]{2,30}",str(v))][:3]
        info["role"]=role
        result[c]=info
    return result


def relations(sheets):
    keys=[]
    for n,f in sheets.items():
        for c in f:
            sig=signature(c)
            if sig and safe(c) and len(f):
                values=f[c].dropna()
                if any(not str(v).strip() or str(v).startswith("=") for v in values):
                    continue
                keys.append((n,c,sig,set(values),len(values)))
    links=[]
    for n,c,sig,vals,size in keys:
        if not vals:
            continue
        for parent,k,sig2,unique,count in keys:
            if parent==n or len(unique)!=len(sheets[parent]):
                continue
            if sig!=sig2 and not (sig2 in MARKERS and tokens(parent)==sig):
                continue
            if sig in MARKERS and c!=k:
                continue
            overlap=len(vals & unique)
            if not overlap:
                continue
            full=overlap==len(vals) and size==len(sheets[n])
            status="verified" if full and sig not in MARKERS else "review"
            if full and len(vals)==size and vals==unique and sig2 not in MARKERS:
                status="review"
            links.append(dict(sheet=n,key=c,parent=parent,target=k,covered=overlap,
                              distinct=len(vals),missing=len(sheets[n])-size,status=status,
                              cardinality="1:1" if len(vals)==size else "N:1"))
    freq=Counter((x["sheet"],x["key"]) for x in links if x["status"]=="verified")
    paths=Counter((x["sheet"],x["parent"]) for x in links if x["status"]=="verified")
    for x in links:
        if freq[x["sheet"],x["key"]]>1 or paths[x["sheet"],x["parent"]]>1:
            x["status"]="review"
        x["label"]=f'{x["sheet"]}.{x["key"]} → {x["parent"]}.{x["target"]}'
    return links


def formula_rules(f):
    rules={}
    for col,c in enumerate(f,1):
        for i,v in enumerate(f[c]):
            if not isinstance(v,str) or not v.startswith("="):
                continue
            rule=parse_conditional_formula(v)
            if not rule:
                continue
            key=(c,re.sub(r"\d+$","",rule["reference"]),rule["operator"],rule["threshold"])
            if key not in rules:
                rules[key]={"cell":get_column_letter(col)+str(f.attrs["excel_rows"][i]),
                            "condition":f'{rule["reference"]} {rule["operator"]} {rule["threshold"]}',
                            "output":c,"rows":0}
            rules[key]["rows"]+=1
    return list(rules.values())


def attach(sheets,edges):
    out={}
    for n,f in sheets.items():
        g=f.copy(deep=False)
        g.attrs["aliases"]=[]
        g.attrs["links"]=[(x["parent"],x["key"]) for x in edges if x["status"]=="verified"
                          and x["sheet"]==n and x["key"]==x["target"]]
        for x in edges:
            if x["sheet"]==n and x["status"]=="verified" and x["key"]!=x["target"]:
                g.attrs["aliases"].append((x["parent"],x["key"],x["target"]))
        out[n]=g
    return out


def describe(sheets,source,use_ai,key=None):
    ai=Local()
    edges=relations(sheets)
    tables={}
    for n,f in sheets.items():
        cols=roles(f)
        tables[n]=dict(rows=len(f),columns=cols,unresolved=f.attrs["unsupported"],
                       rules=formula_rules(source[n]),reading=None,unit=grain(n,f,cols,edges))
    summary=overview(tables,edges)
    schema=Discovery.model_json_schema()
    schema["required"]=["purpose","sheets"]
    about,usage,issue=business.read(key,sheets,tables) if use_ai and key else (None,None,None)
    if about:
        summary["model_title"]=about["title"] or None
        for n,s in about["sheets"].items():
            tables[n]["reading"]=dict(domain=about["sector"],entity=s["row"],role=s["role"],title=s["title"])
    if about or issue:
        return dict(context=summary,tables=tables,links=edges,usage={**ai.usage,**usage},warning=issue,business=about)
    if use_ai:
        batches=[]
        batch={}
        for n,t in tables.items():
            entry=dict(rows=t["rows"],columns=t["columns"],rules=t["rules"][:5],
                       relations=[x["label"] for x in edges if n in (x["sheet"],x["parent"])][:8])
            if len(json.dumps(entry,ensure_ascii=False))>4900:
                entry["columns"]={c:[v["role"],v["distinct"],v.get("examples",[])[:1]] for c,v in t["columns"].items()}
            entry["row_evidence"]=t["unit"]["description"][:300]
            if batch and len(json.dumps({**batch,n:entry},ensure_ascii=False))>4700:
                batches.append(batch)
                batch={}
            batch[n]=entry
        batches.append(batch)
        for idx,batch in enumerate(batches):
            result=ai.request(Discovery,
                "Déduis dans purpose la finalité commune du classeur entier, exprimée en une courte phrase française. "
                "Nomme dans purpose la mesure principale et les entités suivies. Relie-les dans le temps via les clés vérifiées. Les feuilles descriptives apportent du contexte. "
                "En cas de doute, indique plusieurs activités possibles. Pour chaque feuille précise son rôle dans ce processus. "
                "Dans grain, décris une observation en phrase selon row_evidence. Un nom de colonne ne décrit pas une ligne. "
                "Une référence répétée désigne une entité, jamais une clé unique. "
                "Nomme les colonnes exactes pour identifiers, dimensions et indicators. "
                "Pour relations copie exclusivement les libellés proposés. Pour rules utilise uniquement "
                "les adresses cell fournies. Si incertain utilise inconnu ou une liste vide.",
                {"ensemble":summary["basis"][:6] if idx==0 else [summary["title"]],
                 "feuilles":batch},1100,fmt=schema)
            if not result:
                break
            if idx==0:
                accept_title(summary,tables,result.purpose)
            if {r.sheet for r in result.sheets}!=set(batch):
                ai.issue="Profil incomplet. Vérifie les feuilles sans interprétation."
            for reading in result.sheets:
                if reading.sheet not in batch:
                    continue
                t=tables[reading.sheet]
                r=reading.model_dump()
                for k,allowed in (("identifiers",{"clé","référence","dimension"}),
                                  ("dimensions",{"dimension","date","référence"}),
                                  ("indicators",{"mesure"})):
                    r[k]=[c for c in r[k] if c in t["columns"] and t["columns"][c]["role"] in allowed]
                g=t["unit"]
                r["identifiers"]=g["keys"]
                r["references"]=g["references"]
                r["dimensions"]=list(dict.fromkeys(g["dates"]+g["dimensions"]))
                r["grain"]=g["description"]
                r["relations"]=[x for x in r["relations"] if x in batch[reading.sheet]["relations"]]
                r["rules"]=[x for x in r["rules"] if x in {rule["cell"] for rule in t["rules"]}]
                t["reading"]=r
    return dict(context=summary,tables=tables,links=edges,usage=ai.usage,warning=ai.issue,business=None)


_cache={}
_lock=threading.Lock()
_lanes=[threading.Lock() for _ in range(8)]


def forget():
    with _lock:
        _cache.clear()


def discover(filename,raw,header,use_ai=False):
    key=(hashlib.sha256(raw).digest(),header)
    with _lock:
        item=_cache.get(key)
        if item and time.monotonic()-item[0]<600 and (item[1] or not use_ai):
            return item[2]
    # Chat need not wait for an in-flight model call at import.
    if use_ai:
        with _lanes[hash(key)%8]:
            with _lock:
                item=_cache.get(key)
                if item and item[1] and time.monotonic()-item[0]<600:
                    return item[2]
            return build(key,filename,raw,header,True)
    return build(key,filename,raw,header,False)


def build(key,filename,raw,header,ai):
    source=read_excel_file(filename,raw,header_row=header)
    report=describe(catalog(filename,raw,header),source,ai,key)
    with _lock:
        if key not in _cache and len(_cache)>=4:
            del _cache[min(_cache,key=lambda k:_cache[k][0])]
        if ai or key not in _cache or time.monotonic()-_cache[key][0]>=600:
            _cache[key]=(time.monotonic(),ai and not report["warning"],report)
    return report
