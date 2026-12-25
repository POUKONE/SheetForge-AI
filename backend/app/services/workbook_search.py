"""Workbook-wide routing and entity search. No default worksheet is needed."""
import json
import re
from statistics import mean
from .measures import numeric as numeric_columns
from .dialogue import norm, number
from .semantic import has, tokens, forms
from .periods import parse as periods
from .records import (identity, safe, NAMES, GROUPS, WRITE, entity, links, show,
                      brief, ref, numeric, display_rows)


def folded(s):
    return " ".join(re.findall(r"[^\W_]+", norm(s)))


def keyname(c):
    return identity(c) or bool(re.search(r"(^| )(ref|numero|code|matricule|identifiant|reference|sku|id)( |$)",tokens(c)))


def route(sheets,message,selected=None):
    """Return a preference, question, optional clarification. Never sum unrelated sheets."""
    if len(sheets)==1:
        selected=next(iter(sheets))
    for n in sheets:
        prefix=f"Feuille [{n}] · "
        if message.startswith(prefix):
            return n,message[len(prefix):],None
    text=tokens(message)
    for n in sorted(sheets,key=len,reverse=True):
        m=re.search(r"(?:^|\s)(?:dans|sur|de) (?:la |l['’])?(?:feuille |onglet )[\"«']?"+re.escape(norm(n))+r"[\"»']?(?=\s|,|$)",norm(message))
        if m:
            return n,(norm(message)[:m.start()]+" "+norm(message)[m.end():]).strip(' ,'),None
    if selected:
        return selected,message,None
    if text in ("resume cette feuille","analyse cette feuille","combien de ligne","nombre de ligne","how many row"):
        if "ligne" in text or "row" in text:
            return None,message,brief("Lignes par feuille",[f"{n} · {len(f)} lignes" for n,f in sheets.items()]+
                ["Les feuilles peuvent décrire des entités différentes."])
        return None,message,ask_sheet(sheets,message)
    named=[n for n in sheets if has(text,tokens(n))]
    if len(named)==1:
        return named[0],message,None
    ranks={}
    for n,f in sheets.items():
        fields=[c for c in f if safe(c) and any(has(text,w) for w in forms(tokens(c)))]
        labels=[v for c,values in f.attrs["labels"].items() if safe(c) for v in values
                if len(tokens(v))>=3 and has(text,tokens(v)) and tokens(v) not in ("les","des","est","par","sur","une","non","oui","pour","avec")]
        ranks[n]=sum(3+len(tokens(c).split()) for c in fields)+int(bool(labels))
    top=[n for n in ranks if ranks[n]==max(ranks.values()) and ranks[n]]
    if len(top)==1:
        return top[0],message,None
    # « température moyenne par région »: the sheet holding the measure leads, the other one describes the groups.
    holders=[n for n in top if any(any(has(text,w) for w in forms(tokens(c))) for c in numeric_columns(sheets[n]))]
    if len(top)>1 and len(holders)==1:
        return holders[0],message,None
    if len(top)>1 and re.search(r"\b(somme|moyenne|minimum|maximum|mediane|total|repartition|average|sum)\b",text):
        return None,message,ask_sheet(top,message)
    return None,message,None


def ask_sheet(names,q):
    return brief("Plusieurs sources possibles",
                 ["Cette demande peut concerner plusieurs feuilles. Laquelle veux-tu utiliser ?"," · ".join(names)],
                 [f"Feuille [{n}] · {q}" for n in names if len(n)+len(q)<1970],kind="clarify")


def candidates(sheets,q):
    """Match identifiers exactly and names by whole words. Keep all ties."""
    s=norm(q)
    phrase=" "+folded(s)+" "
    words=set(re.findall(r"[\w]+(?:[./-][\w]+)*",s))
    parts=set(phrase.split())
    matches={}
    numeric_key=bool(re.search(r"\b(fiche|id|ref|code|numero|commande|dossier|facture|ticket|matricule)\b",s) or s.isdigit())
    for n,f in sheets.items():
        parents={k for _,k in f.attrs['links']} | {k for _,k,_ in f.attrs.get('aliases',[])}
        names={tokens(c):c for c in f}
        pair=next(((names[a],names[b]) for a,b in [('prenom','nom'),('first name','last name')] if a in names and b in names),None)
        for c in f:
            k=tokens(c)
            if not safe(c) or c in parents:
                continue
            isid=keyname(c)
            if not isid and k not in NAMES and not k.startswith(("nom ","raison sociale","designation","first name","last name","full name","company","customer name","product name")):
                continue
            for i,v in enumerate(f[c]):
                if v is None or str(v).startswith('='):
                    continue
                label=norm(v)
                if not label or len(label)>120:
                    continue
                if isid:
                    if label not in words and not (" " in label and " "+label+" " in " "+s+" "):
                        continue
                    if label.isdecimal() and not numeric_key:
                        continue
                    if label.isalpha() and (len(label)<3 or label in ("est","les","des","sur","par","une","nom","ville","ca","total","prix")):
                        continue
                    rank=4
                else:
                    name=folded(label)
                    if len(name)<3 or name in {"est","les","des","sur","par","une","oui","non","avec","pour","nom","prix","ville","total"}:
                        continue
                    if name not in parts and not (" " in name and " "+name+" " in phrase):
                        continue
                    rank=2 if " " in name else 1
                    if pair:
                        a,b=(folded(f.at[i,col]) for col in pair)
                        if a and b and (" "+a+" "+b+" " in phrase or " "+b+" "+a+" " in phrase):
                            rank=3
                matches[n,i]=max(rank,matches.get((n,i),0))
    if not matches:
        return [],0
    best=max(matches.values())
    hits=[k for k in matches if matches[k]==best]
    if len(hits)>1:
        narrowed=[]
        for n,i in hits:
            f=sheets[n]
            if any(tokens(c) in GROUPS and f.at[i,c] is not None and len(tokens(f.at[i,c]))>=3
                   and has(tokens(q),tokens(f.at[i,c])) for c in f):
                narrowed.append((n,i))
        if narrowed:
            hits=narrowed
    return hits,best


def linked_answer(sheets,n,i,s):
    rel=list(links(sheets,n,i))
    if not rel:
        return None
    t=tokens(s)
    target=[]
    for child,key,indices in rel:
        g=sheets[child]
        fields=[c for c in g if safe(c) and not keyname(c) and any(has(t,w) for w in forms(tokens(c)))]
        filters=[]
        for c,labels in g.attrs['labels'].items():
            if not safe(c) or keyname(c):
                continue
            for val in labels:
                label=tokens(val)
                if len(label)>2 and label not in ("est","les","des","sur","par","une","avec","pour") and has(t,label):
                    filters.append((c,val))
        hints=set(tokens(child).split())|{tokens(c)[3:] for c in g if tokens(c).startswith("id ") and c!=key}
        if fields or filters or any(has(t,h) for h in hints):
            target.append((child,key,indices,fields,filters))
    if not target:
        return None
    focus={"sheet":n,"row":sheets[n].attrs['excel_rows'][i]}
    if len(target)>1:
        return brief("Enregistrements liés",["Plusieurs relations correspondent. Précise la feuille liée."]+[x[0] for x in target],focus=focus)
    child,key,indices,fields,filters=target[0]
    g=sheets[child]
    if re.search(r"\b(sans|sauf|hors|pas|ou|depuis|entre|avant|apres|plus de|moins de|superieur\w*|inferieur\w*)\b|[<>]",s) or any(periods(s)) or len({c for c,_ in filters})!=len(filters):
        return brief("Filtre à préciser",["Je ne peux pas isoler ce sous-ensemble avec certitude. Vérifie les enregistrements liés."],["Ses enregistrements"],focus)
    chosen=[j for j in indices if all(g.at[j,c]==v for c,v in filters)]
    target_key=next((target for parent,k,target in g.attrs.get("aliases",[]) if parent==n and k==key),key)
    context=f"{ref(n,sheets[n],i)} → {child} via {key} = {show(sheets[n].at[i,target_key])}"
    if filters:
        context+=" · "+" et ".join(f"{c} = {v}" for c,v in filters)
    lines=[context,f"{len(chosen)} enregistrement(s) correspondant(s) sur {len(indices)} liés."]
    op=next((k for k in ("somme","total","moyenne","minimum","maximum") if has(t,k)),None)
    if op and chosen:
        measures=[c for c in fields if all(numeric(g.at[j,c]) or g.at[j,c] is None for j in chosen)]
        if len(measures)!=1:
            return brief("Mesure à préciser",[context,"Indique une seule mesure dans "+child+" · "+", ".join(c for c in g if safe(c) and not keyname(c))],focus=focus)
        c=measures[0]
        vals=[g.at[j,c] for j in chosen if numeric(g.at[j,c])]
        if vals:
            calc={"total":sum,"somme":sum,"moyenne":mean,"minimum":min,"maximum":max}[op]
            lines.append(f"{op.capitalize()} de {c} · {number(calc(vals))} sur {len(vals)} valeurs.")
        else:
            lines.append(f"{c} est vide sur ces lignes.")
    for j in chosen[:8]:
        cols=fields or [c for c in g if safe(c) and c!=key][:6]
        lines.append(ref(child,g,j)+" · "+" · ".join(f"{c} = {show(g.at[j,c])}" for c in cols))
    if len(chosen)>8:
        lines.append("Les huit premières lignes sont affichées. Le résultat porte sur toutes les correspondances.")
    return brief("Enregistrements liés",lines,["Montre sa fiche","Compare avec les autres"],focus,"record")


def direct(sheets,message,focus_json=None,preferred=None):
    s=norm(message)
    page=re.fullmatch(r"page ([1-9]\d{0,3}) · (.+)",s)
    offset=0
    if page:
        offset=5*(int(page[1])-1)
        s=page[2]
    if WRITE.search(s) or s.startswith("fiche ligne "):
        return None
    if s in ("analyse ce fichier","analyse les anomalies","resume ce fichier","quelles sont les feuilles"):
        return None
    aggregate=bool(re.search(r"\b(somme|combien|moyenne|pourcentage|taux|total|mediane|repartition|correlation|top|nombre|ecart)\b",s))
    refword=re.search(r"\b(?:son|sa|ses|lui|elle|ce dernier|cette derniere|celui-ci|celle-ci)\b|compare-le|compare-la",s)
    hits,rank=candidates(sheets,s)
    if preferred and len(hits)>1 and has(tokens(message),tokens(preferred)):
        hits=[h for h in hits if h[0]==preferred] or hits
    if rank<=1 and aggregate and len(hits)>1 and not re.search(r"\b(nom|prenom|fiche|client|etudiant|patient|employe)\b",s):
        return None
    if not hits and refword and re.search(r"\b[a-z]+[-_]\d+\b",s):
        return brief("Fiche introuvable",["Vérifie l’identifiant indiqué. Je n’ai pas utilisé la fiche précédente."])
    if not hits and not focus_json and refword:
        return brief("Fiche à préciser",["De qui s’agit-il ? Tu peux indiquer directement son nom ou son identifiant."],kind="clarify")
    if not hits and focus_json and refword:
        try:
            a=json.loads(focus_json)
            n=a['sheet']
            hits=[(n,sheets[n].attrs['excel_rows'].index(a['row']))]
        except (ValueError,TypeError,KeyError):
            return None
    if not hits:
        return None
    if len(hits)>1:
        result=display_rows(sheets,hits,"Plusieurs fiches possibles",offset,query=s)
        for pos,(sheet,index) in enumerate(hits[offset:offset+5],1):
            frame=sheets[sheet]
            extra=[f"{c} = {show(frame.at[index,c])}" for c in frame
                   if safe(c) and tokens(c) in GROUPS and frame.at[index,c] is not None
                   and f"{c} =" not in result["overview"][pos]]
            if extra:
                result["overview"][pos]+=" · "+" · ".join(extra[:2])
        return result
    n,i=hits[0]
    f=sheets[n]
    if not re.search(r"compar|difficul|probleme|historique|anomal|risque|par rapport",s):
        local=[c for c in f if safe(c) and not identity(c) and any(has(tokens(s),x) for x in forms(tokens(c)))]
        if not local or re.search(r"\b(combien|nombre|somme|total)\b",s):
            a=linked_answer(sheets,n,i,s)
            if a:
                return a
    return entity(sheets,n,i,s)
