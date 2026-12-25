"""Natural replies. The model writes the sentences, Python verifies the facts they contain.

A reply that contains an unknown number, month, unit, direction or cause is rejected, and the
verified result is shown in its usual form.
"""
import json
import re

from ..agents.context_model import Local, Strict
from ..agents.provider import AIRefusal, hosted
from .business import memo
from .dialogue import norm, number
from .investigate import MONTHS
from .measures import warning
from .query_engine import Plan
from .records import personal
from .semantic import execute


class Reply(Strict):
    text:str
    questions:list[str]


GUIDE="""Tu es l'assistant de données de l'entreprise décrite dans metier. Réponds au dirigeant comme un collègue compétent
qui connaît le dossier: ton naturel et direct, tutoiement, phrases fluides. Commence par la réponse, sans répéter la question ni saluer.
Adapte la longueur. Un simple chiffre demande 1 ou 2 phrases. Une analyse ou une explication demande 3 à 5 phrases.
Ajoute un éclairage seulement s'il apprend quelque chose de précis tiré de resultat, par exemple l'écart avec le groupe suivant.
Pas de remplissage: jamais de phrase du type « ce chiffre t'aide à », « mérite ton attention » ou « attention toutefois ».
Signale une limite uniquement si resultat en mentionne une qui change la lecture.
Sans titre, liste, tableau ni mise en forme. Emploie les noms du métier plutôt que ceux des colonnes ou du calcul.
Les « lignes » et « valeurs » comptées sont ce que représente une ligne de la feuille: dis des commandes, des relevés, des retours.
N'évoque ni JSON, ni plan, ni modèle, ni indice.
RÈGLES ABSOLUES. Tous les chiffres viennent de resultat, recopiés tels quels et en chiffres. Ne calcule rien, n'arrondis rien,
ne traduis pas un chiffre en moitié, double ou tiers. Une baisse s'écrit sans signe moins: « une baisse de 5 ».
N'ajoute une unité que si elle est fournie. Écris les pourcentages avec % et les mois en toutes lettres. N'affirme aucune cause, prévision ou norme du secteur absente de resultat.
Si resultat contient une question ou un refus, dis simplement ce qui manque et propose ce que tu peux faire avec les données existantes.
questions: jusqu'à 3 suites courtes que l'utilisateur pourrait te poser, calculables avec les colonnes de metier."""

WORDS=dict(trois=3,quatre=4,cinq=5,six=6,sept=7,huit=8,dix=10,onze=11,douze=12,quinze=15,vingt=20,trente=30,cent=100,mille=1000)
UP=r"\b(?:augment\w*|hausse\w*|progress\w*|croissance|grimp\w*)\b"
DOWN=r"\b(?:diminu\w*|baiss\w*|recul\w*|chut\w*|decroi\w*)\b"
CAUSE=r"\b(?:parce qu\w*|a cause d\w*|grace a\w*|en raison d\w*|du fait d\w*|s explique par|est due? a|sont dus? a|provoque\w*|car)\b"
VAGUE=r"\b(?:moitie|tiers|quart|doubl\w*|tripl\w*|fois (?:plus|moins)|million\w*|milliard\w*|dizaine\w*|centaine\w*|millier\w*)\b"
UNITS=r"\d\s?(kwh|mwh|wh|€|eur|euros?|\$|usd|fcfa|°\s?c|°|kg|tonnes?|km|m²|m2|m³|m3|litres?|heures?|minutes?|%|pour cent)(?!\w)"
LOWEST=r"\b(?:le|la|les) plus (?:bas|basse|bas niveau|faible|petite?)s?\b|\bferme\w* la marche\b|\b(?:derniere (?:place|position)|en dernier|en queue|minimum)\b"
HIGHEST=r"\b(?:le|la|les) plus (?:haute?|elevee?|forte?|grande?)s?\b|\b(?:en tete|premiere place|maximum)\b"
SPACES="\u00a0\u202f\u2009"


def flat(text):
    for s in SPACES:
        text=text.replace(s," ")
    return text.replace("\u2212","-").replace("’","'")


def numbers(text):
    """Values with their number of decimals. Codes and ISO dates are handled apart."""
    found=[]
    for m in re.finditer(r"\d{1,3}(?: \d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?",text):
        raw=m[0].replace(" ","").replace(",",".")
        found.append((float(raw),len(raw.split(".")[1]) if "." in raw else 0))
    return found


CODE=r"\b(?=[\w-]*[^\W\d_])(?=[\w-]*\d)[\w-]+\b"
DATE=r"\b\d{4}-\d{2}(?:-\d{2})?\b|\b\d{2}/\d{2}/\d{4}\b"


def months(text):
    plain=norm(text)
    found={i for i,m in enumerate(MONTHS,1) if re.search(rf"\b{m}\b",plain)}
    return found|{int(m) for m in re.findall(r"\b\d{4}-(\d{2})\b",text)}|{int(m) for m in re.findall(r"\b\d{2}/(\d{2})/\d{4}\b",text)}


def unsupported(text,facts,question,rows=()):
    """Return the reason to reject the text, or None. facts is the text of the verified result."""
    text,facts,question=(re.sub(r"\s?\bpour ?cents?\b"," %",flat(x),flags=re.I) for x in (text,facts,question))
    source=facts+" "+question
    lower,origin,verified=norm(text),norm(source),norm(facts)
    for pattern in (CODE,DATE):
        for x in re.findall(pattern,text):
            if x.casefold() not in source.casefold() and not re.fullmatch(r"\d+(?:kwh|mwh|km|kg|m2|m3|h|c)",x.casefold()):
                return "code ou date inconnu"
    if not months(text)<=months(source):
        return "mois absent"
    strip=lambda s:re.sub(DATE," ",re.sub(CODE,lambda m:m[0] if re.fullmatch(r"\d+(?:kwh|mwh|km|kg|m2|m3|h|c)",m[0].casefold()) else " ",s))
    allowed=[v for v,_ in numbers(strip(source))]+[float(y) for y in re.findall(r"\b(\d{4})-\d{2}\b|\b\d{2}/\d{2}/(\d{4})\b",source) for y in y if y]
    def fine(v,digits):
        return any(v==a or round(a,digits)==v and abs(v-a)<=.006*a for a in allowed)
    for v,digits in numbers(strip(text)):
        if not fine(v,digits):
            return "nombre absent"
    for word,v in WORDS.items():
        if re.search(rf"\b{word}\b",lower) and not re.search(rf"\b{word}\b",origin) and not fine(v,0):
            return "nombre absent"
    cut=re.search(r"groupes les plus (faibles|eleves) sont fournis",verified)
    if cut and re.search(LOWEST if cut[1]=="eleves" else HIGHEST,lower):
        return "extrême hors du classement fourni"
    half=bool(re.search(r"(?<![\d,.])50 ?%",facts))
    if any(m[0] not in verified and not (half and m[0]=="moitie") for m in re.finditer(VAGUE,lower)):
        return "ordre de grandeur"
    for u in re.findall(UNITS,text,re.I):
        plain=u.casefold().replace(" ","")
        if plain in ("%","pourcent"):
            if "%" not in source and "pourcent" not in origin:
                return "unité absente"
        elif plain not in source.casefold().replace(" ",""):
            return "unité absente"
    # « car » and « grâce à » are fine in general. They need a proof when the sentence explains a result.
    for sentence in re.split(r"(?<=[.!?;])\s+|\n+",text):
        plain=norm(sentence).replace("'"," ")
        if any(m[0] not in verified for m in re.finditer(CAUSE,plain)) and re.search(rf"\d|{UP}|{DOWN}|\b(?:ecart|variation|difference)",plain):
            return "cause non établie"
    ways=[bool(re.search(p,verified)) for p in (UP,DOWN)]
    ways[1]=ways[1] or bool(re.search(r"\becart[^0-9]{0,60}-\d",verified))
    said=[bool(re.search(p,lower)) for p in (UP,DOWN)]
    if sum(ways)==1 and any(said) and not any(a and b for a,b in zip(ways,said)):
        return "sens contraire"
    # A figure must stay with its own group.
    values={str(r["group"]):number(r["result"]) for r in rows if r.get("group") is not None and r.get("result") is not None}
    for part in re.split(r"[;\n]|[.,](?=\s)",text):
        named=[g for g in values if re.search(rf"(?<!\w){re.escape(flat(g))}(?!\w)",part,re.I)]
        if len(named)==1:
            own={v for v,_ in numbers(flat(values[named[0]]))}
            others={v for g,x in values.items() if g!=named[0] for v,_ in numbers(flat(x))}-own
            if own and any(v in others and v not in own for v,_ in numbers(strip(part))) and not any(v in own for v,_ in numbers(strip(part))):
                return "valeur d’un autre groupe"
    return None


# --- Facts sent to the model ---

NAMES={"sum":"somme","avg":"moyenne","min":"minimum","max":"maximum","count":"nombre de lignes","distinct":"nombre de valeurs distinctes",
       "missing":"nombre de valeurs absentes","rate":"taux en %"}


def facts_of(a):
    if a.get("overview"):
        return dict(constats=a["overview"][:14],choix=a.get("choices",[])[:4])
    p=a["plan"]
    rows=a["rows"]
    out=dict(calcul=a["label"],operation=NAMES.get(p["operation"],p["operation"]),mesure=p.get("column"),feuille=a["worksheet"],
             lignes_retenues=number(a["matched"]),lignes_totales=number(a["total"]))
    shown=lambda v:"indisponible" if v is None else number(v)
    if p.get("group_by"):
        out.update(regroupement=p["group_by"],groupes_affiches=len(rows),groupes_total=a["groups"],
                   resultats=[dict(groupe=str(r["group"]) if r["group"] is not None else "(vide)",valeur=shown(r["result"]),lignes=r["rows"]) for r in rows[:12]])
        values=[r["result"] for r in rows if r["result"] is not None]
        if len(values)>1 and p["operation"] in ("sum","count") and len(rows)==a["groups"] and min(values)>=0 and sum(values)>0:
            total=sum(values)
            out["total"]=number(round(total,6))
            for r,x in zip(rows,out["resultats"]):
                x["part"]=number(round(100*(r["result"] or 0)/total,1))+" %"
        if len(rows)<a["groups"]:
            # The groups left out may hold the other extreme.
            out["classement_partiel"]=(f"Seuls les {len(rows)} groupes les plus {'faibles' if p.get('order')=='asc' else 'élevés'} "
                                       "sont fournis. Ne dis rien des autres.")
        elif len(values)>1:
            out["ecart_entre_le_plus_haut_et_le_plus_bas"]=number(round(max(values)-min(values),6))
    else:
        out["resultat"]=shown(rows[0]["result"])
    absent=sum(r["missing"] for r in rows)
    if absent and p["operation"]!="missing":
        out["valeurs_absentes_exclues"]=absent
    if a.get("commentary"):
        out["constats"]=a["commentary"]
        for line in a["commentary"]:
            if m:=re.search(r"^Écart du second résultat par rapport au premier · (-?)[\d]",flat(line)):
                out["sens"]="baisse" if m[1] else "hausse"
    if a.get("insight"):
        out["remarque"]=a["insight"]
    if a.get("additional"):
        out["autres_calculs"]=[facts_of(x) for x in a["additional"]]
    return out


def private_values(sheets):
    return {v for f in sheets.values() for c in f if personal(c) for v in f[c].dropna() if isinstance(v,str) and len(v.strip())>=3}


def compose(question,facts,about,private=(),rows=(),sheets=None,names=None):
    """Return (text, follow-up questions, AI call). The text is None when it is missing or not verified."""
    ai=Local(quick=True)
    body=json.dumps(dict(question=question,resultat=facts),ensure_ascii=False)
    # Personal values found in the result are replaced before sending, then put back.
    aliases={}
    for v in sorted((v for v in private if v in body),key=len,reverse=True):
        alias=f"Personne_{len(aliases)+1}"
        body=re.sub(rf"(?<!\w){re.escape(v)}(?!\w)",alias,body)
        if alias in body:
            aliases[alias]=v
    source=json.dumps(facts,ensure_ascii=False)
    back=lambda s:re.sub(r"Personne_\d+",lambda m:aliases.get(m[0],m[0]),s)
    data={**json.loads(body),"metier":memo(about,names)}
    # One rewrite is allowed, knowing why the first text was refused.
    for _ in range(2):
        reply=ai.request(Reply,GUIDE,data,600)
        if not reply:
            return None,[],ai
        text,reason=reviewed(reply.text,back,source,question,rows)
        ai.trace.append(dict(stage="Vérification",status=reason or "ok"))
        if not reason:
            break
        data["texte_refuse"]=dict(texte=reply.text,motif=reason,consigne="Réécris en corrigeant ce point, avec les seuls faits de resultat.")
    ideas=[q for q in (" ".join(back(x).split()) for x in reply.questions[:3]) if 8<=len(q)<=140 and "Personne_" not in q
           and not (sheets and warning(q,sheets))]
    return None if reason else text,ideas,ai


def reviewed(written,back,source,question,rows):
    text=re.sub(r"\n{3,}","\n\n",re.sub(r"\*\*|__|`|^[#>\-•] *","",back(written),flags=re.M)).strip()
    reason="longueur" if not 2<=len(text)<=1500 else "nom inconnu" if re.search(r"Personne_\d",text) else unsupported(
        text,source,question,rows)
    return text,reason


def add_usage(answer,usage):
    if not usage.get("api_calls"):
        return
    old=answer["usage"]
    a,b=old.get("total_tokens"),usage.get("total_tokens")
    total=dict(old,api_calls=old["api_calls"]+usage["api_calls"],total_tokens=None if a is None or b is None else a+b,
               model=usage.get("model") or old.get("model"))
    answer["usage"]=total


def widen(answer,sheets):
    """« Quel site consomme le plus ? » is clearer with the next groups beside the first one."""
    p=answer.get("plan") or {}
    if p.get("limit")!=1 or not p.get("group_by") or answer.get("groups",0)<2 or answer.get("additional") or answer.get("commentary"):
        return
    try:
        more=execute(sheets,answer["worksheet"],Plan.model_validate({**p,"limit":3}),answer["usage"])
    except (ValueError,KeyError,TypeError):
        return
    if more["rows"][0]==answer["rows"][0]:
        answer.update({k:more[k] for k in ("rows","label","insight","plan")})


def speak(answer,question,about,sheets):
    """Add a natural text to a verified answer. The figures stay available beside it."""
    try:
        if answer.get("text") or not hosted():
            return answer
    except AIRefusal:
        return answer
    name=answer.get("worksheet")
    widen(answer,sheets)
    text,ideas,ai=compose(question,facts_of(answer),about,private_values(sheets),answer.get("rows") or (),sheets,
                          [name] if name in sheets and not answer.get("additional") else None)
    add_usage(answer,ai.usage)
    if text:
        answer["text"]=text
        answer["questions"]=ideas
    elif ai.diagnostic.get("message"):
        answer["ai_notice"]=ai.diagnostic["message"]
    return answer
