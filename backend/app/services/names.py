"""Readable names for linked codes: « Lyon » for « M01 ». Read live from the approved fields; stored codes never change."""
from collections import Counter
import re

from .dialogue import norm
from .discovery import MARKERS, signature
from .records import personal, tokens

TITLES={"nom","libelle","designation","intitule","name","label"}
RESERVED={"(vide)","Autres groupes (cumul)"}


def naming(sheet,fields,target):
    """Column that names the entity of a sheet: « Magasin » or « Nom_Magasin » in Magasins, not « Nom_Responsable »."""
    entity=set(tokens(sheet).split())
    subject=entity|set((signature(target) or "").split())
    found=[]
    for f in fields:
        if f["name"]==target or f["kind"]!="text" or f["formula"]:
            continue
        words=set(tokens(f["name"]).split())
        if words & (MARKERS-entity):
            continue
        if words==entity or words=={"raison","sociale"}:
            found.insert(0,f["name"])
        elif words & TITLES and words-TITLES<=subject|{"complet","de","du","la"}:
            found.append(f["name"])
    return found[0] if found else None


def heading(field,coded=False,others=()):
    """« Montant_HT » becomes « Montant HT ». A code shown by its name loses its « Code »: « Magasin ». Same rule in model.ts."""
    def plain(s):
        return re.sub("_+"," ",s).strip() or s
    full=plain(field)
    if not coded:
        return full
    short=re.sub(r"^(code|id|identifiant|r[ée]f[ée]rence|r[ée]f|num[ée]ro|num)\s+(d[eu]s?\s+(la\s+)?|d['’]|l['’])?|\s+(code|id)$","",full,flags=re.I).strip()
    if not short or short==full or any(o!=field and plain(o).lower()==short.lower() for o in others):
        return full
    return short[0].upper()+short[1:]


def labels(pairs,private):
    """One distinct label per code. Homonyms keep their code: « Marc Roux (C0001) »."""
    names={str(code):" ".join(name.split()) for code,name in pairs if code is not None and isinstance(name,str) and name.strip()}
    count=Counter(names.values())
    result={}
    for code,name in names.items():
        # A very short personal name would escape the masking done before a hosted call.
        plain=count[name]==1 and name not in RESERVED and (name==code or name not in names) and not (private and len(name)<3)
        result[code]=name if plain else f"{name} ({code})"
    return result if len(set(result.values()))==len(result) else {}


def linked_names(db,spec,index,expr):
    """{key column: (naming column, {code: label})} for the links of one module."""
    found={}
    for e in spec["links"]:
        if e["child"]!=index:
            continue
        parent=spec["modules"][e["parent"]]
        column=naming(parent["sheet"],parent["fields"],e["target"])
        if not column:
            continue
        rows=db.execute(f"SELECT {expr(parent,e['target'])},{expr(parent,column)} FROM records WHERE module=?",(e["parent"],))
        known=labels(rows,personal(column) or personal(e["key"]))
        if known:
            found[e["key"]]=(column,known)
    return found


def searching(db,m,names,q,expr):
    """Search the stored text, and the names shown instead of the codes."""
    text=norm(q)
    sql,args="instr(search,?)>0",[text]
    for i,(key,(_,known)) in enumerate(names.items()):
        hits={code for code,name in known.items() if text in norm(name)}
        if hits:
            db.create_function(f"sf_hit{i}",1,lambda v,hits=hits:v in hits,deterministic=True)
            sql+=f" OR sf_hit{i}(CAST({expr(m,key)} AS TEXT))"
    return f" AND ({sql})",args
