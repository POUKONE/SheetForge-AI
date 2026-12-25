"""What the workbook is for, as read by the hosted model from all its rows.

The reading guides plans, wording and the proposed application. It never supplies a figure:
names are checked against the workbook and sentences containing numbers are dropped.
"""
import hashlib
import os
import re
import threading
import time
import unicodedata
from collections import Counter, OrderedDict

from openpyxl.utils import column_index_from_string

from ..agents.context_model import Local, Strict
from ..agents.provider import AIRefusal, hosted
from .measures import RELATED, fits, head
from .records import brief, personal, priorities, safe
from .semantic import has, tokens

# About 130 000 tokens for tables of codes and figures. The free Gemini plan refuses the
# questions that follow a larger reading. Above this, large sheets are read by spread rows,
# with a summary of every column computed from all rows.
CHARS=150_000
MOST=400_000
CELL=80
RETRY=60


class Sheet(Strict):
    sheet:str
    title:str
    role:str
    row:str
    useful:bool
    measure:str
    aggregate:str
    group:str


class Column(Strict):
    sheet:str
    column:str
    meaning:str
    unit:str
    synonyms:list[str]


class Business(Strict):
    title:str
    sector:str
    description:str
    sheets:list[Sheet]
    columns:list[Column]
    questions:list[str]
    watch:list[str]


GUIDE="""Tu découvres le classeur d'une entreprise. Lis toutes les feuilles et toutes les lignes, puis explique son métier
comme un consultant qui a compris l'activité et qui s'adresse simplement au dirigeant.
title: nom court d'une application qui remplacerait ce classeur, en français courant avec espaces et accents. sector: secteur d'activité.
description: 2 à 4 phrases claires. Ce que l'entreprise suit, pourquoi, et comment les feuilles se complètent.
sheets: une entrée par feuille. title: nom parlant du module. role: à quoi sert la feuille. row: ce que représente une ligne.
useful: false pour une feuille de notes, de paramètres ou vide. measure: colonne numérique la plus utile, sinon chaîne vide.
aggregate: sum si la mesure s'additionne, mean pour une température, un taux, un prix ou une note, count sans mesure.
group: colonne de catégories la plus utile pour un graphique, sinon chaîne vide.
columns: chaque colonne. meaning: son sens dans ce métier. unit: uniquement si elle est écrite dans le classeur, sinon chaîne vide.
synonyms: jusqu'à 5 mots qu'un utilisateur emploierait pour cette même grandeur. Jamais une grandeur différente.
questions: 5 questions concrètes que le dirigeant poserait, chacune calculable avec une somme, une moyenne, un classement
ou une évolution sur les colonnes existantes. watch: jusqu'à 4 points à surveiller dans ce métier.
Une colonne calculée par une règle prend le sens de la colonne dont elle dépend.
Copie exactement les noms de feuilles et de colonnes. N'écris aucun chiffre et n'invente aucun fait.
Si l'activité est incertaine, dis-le dans description."""


# --- The whole workbook as text ---

def cell(v):
    if v is None:
        return ""
    if isinstance(v,float):
        return f"{v:.10g}"
    text=str(v)
    return "" if text.startswith("=") else re.sub(r"[|\s]+"," ",text)[:CELL]


def room():
    """SHEETFORGE_READING_CHARS raises the size of the reading, for a paid Gemini plan."""
    try:
        return min(MOST,max(10_000,int(os.environ.get("SHEETFORGE_READING_CHARS",""))))
    except ValueError:
        return CHARS


def shares(sizes,total):
    """Small sheets are kept whole. The others share what is left."""
    result={}
    for i,(n,size) in enumerate(sorted(sizes.items(),key=lambda x:x[1])):
        given=min(size,total//(len(sizes)-i))
        result[n]=given/size if size else 1
        total-=given
    return result


def overview(frame,columns,info):
    """One line per column, computed from all rows."""
    lines=[]
    for c in columns:
        x=frame[c].dropna()
        role=info.get(c,{}).get("role")
        if not len(x) or role is None:
            continue
        if role=="mesure":
            text=f"de {cell(float(x.min()))} à {cell(float(x.max()))}, moyenne {cell(round(float(x.mean()),2))}"
        elif role=="date":
            text=f"{x.nunique()} dates"
            if all(re.match(r"\d{4}-\d{2}",str(v)) for v in x):
                text+=f", de {cell(min(map(str,x)))} à {cell(max(map(str,x)))}"
        else:
            counts=x.map(cell).value_counts()
            text=f"{len(counts)} valeurs différentes"
            if len(counts)<=40:
                text+=" : "+", ".join(f"{v} ({k})" for v,k in counts.items())
        missing=len(frame)-len(x)
        lines.append(f"- {c} : {text}"+(f", {missing} vides" if missing else ""))
    return lines


def condition(frame,text):
    """« C2 > 30 » becomes « Energie > 30 »."""
    m=re.match(r"\$?([A-Z]{1,3})\$?\d+(?= )",text)
    i=column_index_from_string(m[1])-1 if m else -1
    return str(frame.columns[i])+text[m.end():] if 0<=i<len(frame.columns) else text


def workbook_text(sheets,tables):
    """Return the text and, for each sheet, the number of rows it contains."""
    parts,read=[],{}
    sizes={}
    bodies={}
    for n,f in sheets.items():
        columns=[c for c in f if safe(c) and not personal(c)]
        rows=["|".join(cell(v) for v in row) for row in f[columns].itertuples(index=False,name=None)] if columns else []
        bodies[n]=(columns,rows)
        sizes[n]=sum(map(len,rows))+len(rows)
    share=shares(sizes,room())
    for n,(columns,rows) in bodies.items():
        kept=rows
        if share[n]<1 and rows:
            count=max(1,int(len(rows)*share[n]))
            kept=[rows[i*len(rows)//count] for i in range(count)]
        read[n]=len(kept) if columns else 0
        hidden=[c for c in sheets[n] if c not in columns]
        rules=[f'{x["output"]} dépend de {condition(sheets[n],x["condition"])}' for x in tables[n]["rules"][:8]]
        parts.append("\n".join([f"### Feuille : {n}",f"{len(rows)} lignes, {len(kept)} fournies",
            *([f"Colonnes dont les valeurs sont masquées : {', '.join(hidden)}"] if hidden else []),
            *(["Règles de calcul : "+" ; ".join(rules)] if rules else []),
            *(["Résumé calculé sur toutes les lignes :",*overview(sheets[n],columns,tables[n]["columns"])] if len(kept)<len(rows) else []),
            "|".join(columns),*kept]))
    return "\n\n".join(parts),read


# --- Checks ---

def prose(text,limit):
    """Plain sentences without figures. Names such as CO2 or A01 are kept."""
    text=re.sub(r"[*_#`<>]{2,}|[<>`]","",text)
    kept=[s for s in re.split(r"(?<=[.!?])\s+"," ".join(text.split())) if s and not re.search(r"(?<![\w-])\d",s)]
    result=""
    for s in kept:
        if len(result)+len(s)>=limit:
            break
        result+=(" " if result else "")+s
    return result


def synonyms(sheets,name,column,words):
    """Never let a synonym point to another quantity: the measure check relies on them."""
    kept=[]
    own=[g for g in RELATED if any(has(tokens(column),w) for w in g)]
    for w in dict.fromkeys(tokens(x) for x in words[:8]):
        if not 3<=len(w)<=40 or re.search(r"\d",w) or not head(w):
            continue
        if any(c!=column and fits(w,c,strict=True) for f in sheets.values() for c in f):
            continue
        groups=[g for g in RELATED if any(has(w,x) for x in g)]
        if groups and own and not any(g in own for g in groups):
            continue
        kept.append(w)
    return kept[:5]


def validate(b,sheets,tables,text):
    """Keep only what the workbook confirms."""
    result=dict(title=prose(b.title,90),sector=prose(b.sector,80),description=prose(b.description,700),sheets={},columns={},
                questions=[],watch=[p for p in (prose(x,200) for x in b.watch[:4]) if p])
    for s in b.sheets:
        if s.sheet not in sheets or s.sheet in result["sheets"]:
            continue
        cols=tables[s.sheet]["columns"]
        measure=s.measure if cols.get(s.measure,{}).get("role")=="mesure" else ""
        group=s.group if s.group in cols and cols[s.group]["role"] in ("dimension","référence") and 1<cols[s.group]["distinct"]<=100 else ""
        result["sheets"][s.sheet]=dict(title=prose(s.title,72) or s.sheet[:72],role=prose(s.role,240),row=prose(s.row,200),
            useful=s.useful,measure=measure,group=group,
            aggregate=s.aggregate if measure and s.aggregate in ("sum","mean") else "count")
    if not result["sheets"] or not result["description"]:
        return None
    written=tokens(text)
    for c in b.columns:
        if c.sheet not in sheets or c.column not in sheets[c.sheet]:
            continue
        unit=c.unit.strip()[:12]
        # A unit is a fact. It must be written somewhere in the workbook.
        known=unit and (has(written,tokens(unit)) if tokens(unit) else unit in text)
        result["columns"].setdefault(c.sheet,{})[c.column]=dict(meaning=prose(c.meaning,160),unit=unit if known else "",
            synonyms=synonyms(sheets,c.sheet,c.column,c.synonyms))
    for cols in result["columns"].values():
        shared=Counter(w for x in cols.values() for w in x["synonyms"])
        for x in cols.values():
            x["synonyms"]=[w for w in x["synonyms"] if shared[w]==1]
    result["questions"]=[q for q in (" ".join(x.split())[:160] for x in b.questions[:6]) if q.endswith("?") or len(q)>12][:5]
    return result


# --- One reading per workbook ---

_cache=OrderedDict()
_failed={}
_lock=threading.Lock()
_lanes=[threading.Lock() for _ in range(8)]


def key_of(raw,header):
    return hashlib.sha256(raw).digest(),header


def known(key):
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
        return _cache.get(key)


def forget():
    with _lock:
        _cache.clear()
        _failed.clear()


def read(key,sheets,tables):
    """Return (reading, usage, issue). Later calls for the same workbook are free."""
    none=dict(api_calls=0,total_tokens=0)
    try:
        if not hosted():
            return None,none,None
    except AIRefusal as exc:
        return None,none,str(exc)
    with _lanes[hash(key)%8]:
        found=known(key)
        if found:
            return found,none,None
        with _lock:
            stamp,issue=_failed.get(key,(0,None))
        if issue and time.monotonic()-stamp<RETRY:
            return None,none,issue
        text,lines=workbook_text(sheets,tables)
        ai=Local()
        reply=ai.request(Business,GUIDE,{"classeur":text},6000,think="LOW")
        result=validate(reply,sheets,tables,text) if reply else None
        if result:
            result["read"]={n:[lines[n],len(f)] for n,f in sheets.items()}
        with _lock:
            if result:
                _cache[key]=result
                while len(_cache)>32:
                    _cache.popitem(last=False)
                _failed.pop(key,None)
            else:
                if len(_failed)>200:
                    _failed.clear()
                _failed[key]=(time.monotonic(),ai.issue or "La lecture du classeur par l’IA n’a pas pu être vérifiée.")
                return None,ai.usage,_failed[key][1]
        return result,ai.usage,None


# --- Uses ---

def memo(about,names=None):
    """Short version for prompts."""
    if not about:
        return None
    return dict(activite=about["description"],secteur=about["sector"],
        feuilles={n:f'{s["role"]} Une ligne : {s["row"]}' for n,s in about["sheets"].items() if not names or n in names},
        colonnes={n:{c:x["meaning"]+(f' ({x["unit"]})' if x["unit"] else "") for c,x in list(cols.items())[:40]}
                  for n,cols in about["columns"].items() if not names or n in names},
        a_surveiller=about["watch"])


def equip(sheets,about):
    """Give the planners the meaning of each sheet. The cached frames are not changed."""
    if not about:
        return sheets
    result={}
    for n,f in sheets.items():
        g=f.copy(deep=False)
        s,cols=about["sheets"].get(n,{}),about["columns"].get(n,{})
        g.attrs["business"]=dict(activity=about["description"],role=s.get("role",""),row=s.get("row",""),
            meanings={c:x["meaning"] for c,x in cols.items()},synonyms={c:x["synonyms"] for c,x in cols.items()})
        result[n]=g
    return result


HELLO=r"(?:bonjour|bonsoir|salut|coucou|hello|hi|hey)(?: (?:a toi|sheetforge|tout le monde|comment (?:ca va|vas tu)|ca va))?"
THANKS=r"(?:ok |super |parfait |tres bien )?(?:merci|thanks|thank you)(?: (?:beaucoup|bien|a toi|pour (?:ton|votre) aide))?|super|parfait|genial|tres bien"
HELP=r"(?:que|qu est ce que) (?:peux tu|sais tu|tu peux|tu sais) (?:faire|m aider)(?: pour moi)?|comment peux tu m aider|aide(?: moi)?|help"
MEANING=r"\b(?:signifie|veut dire|c est quoi|qu est ce qu|definition|a quoi correspond|que represente|a quoi sert)\b"


ABOUT=r"\b(?:de quoi (?:parle|s agit)|(?:quel|quelle) est (?:mon |ma |le |la |l )?(?:metier|activite|domaine|secteur)|as tu compris|qu as tu compris|a quoi sert (?:ce|le) (?:classeur|fichier)|(?:explique|presente|decris)(?: moi)? (?:ce|le|mon) (?:classeur|fichier|metier|activite)|mon activite)\b"
WATCH=r"\b(?:surveiller|points? d attention|points? de vigilance|vigilant\w*|que me conseilles tu|quoi faire attention)\b"


def plain(question):
    text=unicodedata.normalize("NFKD",re.sub(r"['’-]"," ",question)).encode("ascii","ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+"," ",text).strip()


def vigilance(question,about,report,sheets):
    """Observed signals first, then the points linked to the trade."""
    if not about or not re.search(WATCH,plain(question)):
        return None
    lines=[]
    for n,t in report["tables"].items():
        for x in t["rules"][:3]:
            seen=sheets[n][x["output"]].value_counts()
            if safe(x["output"]) and 1<=len(seen)<=5:
                lines.append(f"{n} · {x['output']} · "+", ".join(f"{v} ({k} ligne{'s' if k>1 else ''})" for v,k in seen.items())+".")
    lines+=[x for x in priorities(sheets)["overview"] if " · " in x]
    lines+=["Point lié à l’activité · "+w for w in about["watch"]]
    return brief("Points à surveiller",lines[:12],choices=about["questions"][:3],kind="watch")


def talk(question,about,sheets):
    """Greetings and vocabulary. No calculation, and no call for the greetings."""
    raw=plain(question)
    activity=about["description"] if about else ""
    ideas=about["questions"][:3] if about else ["Résume ce classeur","Analyse les anomalies"]
    text=None
    if re.fullmatch(HELLO,raw):
        text="Bonjour ! "+("J’ai lu ton classeur. "+activity+" Par quoi veux-tu commencer ?" if about else "Pose-moi une question sur ton classeur, je fais les calculs pour toi.")
    elif re.fullmatch(THANKS,raw):
        text,ideas="Avec plaisir ! Dis-moi si tu veux creuser un autre point.",ideas[:2]
    elif re.fullmatch(HELP,raw):
        text=((activity+" ") if activity else "")+"Je peux calculer un total ou une moyenne, classer des groupes, comparer deux périodes, suivre une évolution, repérer des valeurs inhabituelles et t’expliquer chaque résultat. Je consulte tes données sans jamais les modifier."
    elif about and re.search(ABOUT,raw) and len(raw.split())<=12:
        roles=[f"{s['title']} · {s['role']}" for s in about["sheets"].values() if s["useful"] and s["role"]]
        return {**brief("Ce que j’ai compris",[activity,*roles[:8]],choices=ideas,kind="meaning"),"text":activity}
    if text:
        return {**brief("Conversation",[text],choices=ideas,kind="talk"),"text":text}
    if about and re.search(MEANING,raw) and not re.search(r"\b(ligne|classeur|fichier|resultat|calcul)\b",raw):
        asked=tokens(question)
        lines=[f"{c} (feuille {n}) · {x['meaning']}"+(f" Unité · {x['unit']}." if x["unit"] else "")
               for n,cols in about["columns"].items() for c,x in cols.items() if x["meaning"] and has(asked,tokens(c))]
        lines+=[f"{n} · {s['role']}" for n,s in about["sheets"].items() if s["role"] and has(asked,tokens(n))]
        if lines:
            return brief("Signification",list(dict.fromkeys(lines))[:6],kind="meaning")
    return None
