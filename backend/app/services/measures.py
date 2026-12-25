"""Refuse a calculation when the requested measure is not in the workbook.

The model may silently replace an absent measure with an available column. Python
extracts the measure named in the question and looks for it in the workbook.
"""
import re
from difflib import SequenceMatcher
from .dialogue import norm
from .semantic import tokens, has
from .vocabulary import forms


class MissingMeasure(ValueError):
    """The workbook cannot answer. Asking the model again would not help."""
    usage=None


# Used only to accept a column already chosen, never to choose one.
RELATED=[
    {"ca","chiffre d affaire","montant","vente","revenu","recette","revenue","sale","amount","panier","commande","achat","facturation","encaissement"},
    {"energie","consommation","kwh","electricite","energy","consumption"},
    {"temperature","chaleur"},
    {"salaire","masse salariale","remuneration","paie","salary"},
    {"cout","depense","charge","cost","frais"},
    {"prix","tarif","price"},
    {"quantite","qte","qty","quantity","volume"},
    {"note","moyenne","resultat","score"},
    {"effectif","population","employe","habitant"},
    {"duree","temp","delai","duration"},
    {"superficie","surface","area"},
    {"benefice","profit","marge"},
]
UNITS=set("eur euro usd fcfa kg g km m m2 m3 kwh mwh wh h heure jour litre l unite c ht ttc pct".split())
AGG="moyen|moyenne|total|totale|totaux|somme|maximal|maximale|maximaux|minimal|minimale|minimaux|maximum|minimum|max|min|average|mean|sum|cumule|cumulee"
# These words never belong to the name of a measure.
STOP=set(AGG.split("|"))|set("""le la les l un une de du des d et ou a au aux en dans sur pour par avec sans dont qui que qu quel quelle est
 sont etait ont avait ce cet cette mon ma me mes ton ta tes son sa ses notre nos votre vos leur je tu il elle on nous vous y t
 donne donner moi calcule calculer affiche afficher montre dis dit fais faire fait analyse analyser compare comparer explique veux
 voudrais peux entre puis ainsi aussi selon chaque tout toute tous plus moins combien pourquoi comment quand
 depuis stp svp merci bonjour
 depasse depassent the of what is are was by for in and show give compute my our how many much per with has have
 se s n ne pas si evolue evoluent varie varient baisse baissent augmente augmentent diminue diminuent""".split())
# Words that describe the request or the period rather than the measured quantity.
GENERIC=set("""valeur niveau chiffre mesure indicateur donnee resultat nombre quantite montant taux part evolution tendance variation
 repartition difference ecart comparaison classement synthese bilan calcul statistique ensemble general generale global globale
 annuel annuelle mensuel mensuelle hebdomadaire quotidien quotidienne journalier journaliere trimestriel trimestrielle
 mois an annee jour semaine trimestre periode date janvier fevrier mars avril mai juin juillet aout septembre octobre novembre
 decembre observe observee releve relevee mesuree enregistre enregistree constate constatee ligne releve enregistrement fichier
 classeur feuille tableau colonne groupe categorie haut haute bas basse eleve elevee faible fort forte grand grande petit petite
 meilleur meilleure premier premiere dernier derniere exact exacte reel reelle actuel actuelle value level number overall
 monthly yearly daily trend anomalie correlation lien relation autre meme numerique
 atteint atteinte obtenu obtenue realise realisee classe personne""".split())
# tokens() removes the final s, also from « puis » or « tous ».
STOP|={tokens(w) for w in STOP}-{""}
GENERIC|={tokens(w) for w in GENERIC}-{""}
WORD=r"\b(?!(?:"+"|".join(sorted(STOP,key=len,reverse=True))+r")\b)[a-z][a-z0-9]*"
NAME=rf"{WORD}(?: {WORD})*"
PHRASE=rf"{NAME}(?: (?:de la|de l|de|du|des|d) {NAME})*"
ART=r"(?:(?:de la|de l|de|du|des|d|of the|of|la|le|les|l|the) )?"
SIZE="haut|haute|bas|basse|eleve|elevee|faible|fort|forte|grand|grande|petit|petite|important|importante"
OVER=r"(?:superieur|superieure|inferieur|inferieure|egal|egale) a|au dessus de|en dessous de|depasse|depassent|plus de|moins de|au moins|au plus"


def head(text):
    """Drop the words that surround a measure."""
    return [w for w in text.split() if w not in GENERIC and w not in STOP and w not in UNITS and not w.isdigit()]


def close(a,b):
    if a==b:
        return True
    if min(len(a),len(b))>=4 and (a.startswith(b) or b.startswith(a)):
        return True
    if min(len(a),len(b))<5 or a[0]!=b[0]:
        return False
    # Same family (energie, energetique) or a typing error (temprature).
    return a[:5]==b[:5] or SequenceMatcher(None,a,b).ratio()>=.85


def fits(phrase,column,strict=False):
    """Does this phrase designate this column? strict requires its whole name."""
    name=tokens(re.sub(r"(?<=[a-zà-ÿ]{2})(?=[A-Z])"," ",str(column)))
    known=forms(name)
    if any(has(phrase,k) for k in known):
        return True
    parts=[w for w in name.split() if w not in UNITS]
    said=phrase.split()
    if parts and all(any(close(w,p) for w in said) for p in parts):
        return True
    if strict:
        return False
    for group in RELATED:
        if any(has(phrase,w) for w in group) and any(has(name,w) for w in group):
            return True
    first=head(phrase)[:1]
    return bool(first) and any(close(first[0],p) for p in parts)


def alias(phrase,sheets,name,column):
    """Word of the trade recorded for this column when the workbook was read."""
    words=sheets[name].attrs.get("business",{}).get("synonyms",{}).get(column,()) if name in sheets else ()
    return any(has(phrase,w) for w in words)


def requested(question,study=False):
    """Groups of phrases. In each group, one phrase must designate the calculated measure."""
    text=tokens(question)
    found=[]
    # Words around an aggregate: « pression moyenne », « moyenne de la pression ».
    for m in re.finditer(rf"\b(?:{AGG})\b",text):
        before=re.search(rf"({PHRASE}) $",text[:m.start()])
        after=re.match(rf" ({ART})({PHRASE})",text[m.end():])
        # « total clair » is not a measure, unlike « average pressure » or « moyenne pression par site ».
        if after and not after[1] and m.start() and m[0] not in ("average","mean","sum","max","min"):
            after=None
        found.append(([before[1]] if before else [])+([after[2]] if after else []))
    patterns=[rf"\b({PHRASE}) (?:la|le|les) (?:plus|moins) (?:{SIZE})\b",
              rf"\b(?:la|le|les) (?:plus|moins) (?:{SIZE}) ({PHRASE})",
              rf"\b(?:quelle|quel) (?:est|etait|sont) (?:la|le|les|l) ({PHRASE})",
              rf"\bwhat (?:is|was) the ({PHRASE})"]
    if study:
        patterns+=[rf"\b(?:evolution|tendance|variation|anomalie|baisse|hausse|comparaison)(?: {WORD})? (?:de la|de l|de|du|des|d) ({PHRASE})",
                   rf"\b(?:pourquoi|comment|compare|analyse) (?:la |le |les |l )?({PHRASE})",
                   rf"\b(?:entre|et) (?:la |le |les |l )?({PHRASE})"]
    for p in patterns:
        found.extend([m[1]] for m in re.finditer(p,text))
    return [g for g in found if g]


def thresholds(question):
    """Quantity compared with a number: « pression superieure a 16 », « depassent 16 de pression »."""
    text=tokens(question)
    found=[]
    for m in re.finditer(rf"\b(?:{OVER}) \d+(?: \d+)?",text):
        before=re.search(rf"({PHRASE}) $",text[:m.start()])
        after=re.match(rf"(?: [a-z0-9]+)? (?:de|d) (?:la |l )?({PHRASE})",text[m.end():])
        # An explicit « 16 de pression » names the quantity better than the rows before it.
        found.append([after[1]] if after and head(after[1]) else [before[1]] if before else [])
    return [g for g in found if g]


def context(sheets):
    """Sheet names and categories are not measures: « moyenne des releves », « total de Paris »."""
    words={tokens(n) for n in sheets}
    for f in sheets.values():
        words.update(tokens(v) for labels in f.attrs.get("labels",{}).values() for v in labels)
    return {w for w in words if len(w)>1}


def numeric(f):
    return [c for c in f if len(s:=f[c].dropna().head(12)) and all(type(v) in (int,float) for v in s)
            and not re.match(r"(?:id|code|numero|ref)\b|.*\bid$",tokens(c))]


def check(question,sheets,chosen,groups,axes=()):
    """chosen contains the (sheet, column) pairs used for the calculation, axes the grouping columns."""
    names=[c for _,c in chosen]
    known=context(sheets)
    fields=[(n,c) for n,f in sheets.items() for c in f]
    for group in groups:
        if any(fits(x,c) for x in group for c in [*names,*axes]) or any(alias(x,sheets,n,c) for x in group for n,c in chosen):
            continue
        # Skip the rows and categories, then the closest phrase names the measure.
        phrase=next((x for x in group if head(x) and not any(has(x,w) for w in known)
                     and not any(close(head(x)[0],k) for k in known)),None)
        if phrase is None:
            # « quantite » is often a filler word, except when a numeric column has this name.
            if any(has(x,w) for x in group for w in known):
                continue
            phrase=group[0]
        other=[(n,c) for n,c in fields if fits(phrase,c,strict=True)]
        if other:
            if any(c in numeric(sheets[n]) for n,c in other):
                raise ValueError(f"La question porte sur {other[0][1]}, pas sur {names[0] if names else 'une autre mesure'}.")
            continue
        if not head(phrase) or any(fits(phrase,c) or alias(phrase,sheets,n,c) for n,c in fields):
            continue
        raise missing(" ".join(head(phrase)),sheets,question)


def warning(question,sheets):
    """Notice for a general check that ignores the measure named in the question."""
    try:
        check(question,sheets,[],requested(question,study=True))
    except MissingMeasure as exc:
        return str(exc)
    except ValueError:
        pass
    return None


def missing(term,sheets,question=""):
    # Give the word back as it was typed, with its accents.
    words=re.findall(r"[^\W\d_]+",question)
    shown=" ".join(next((w.lower() for w in words if tokens(w)==t),t) for t in term.split())
    found=[f"{n} ({', '.join(cs[:6])})" for n,f in list(sheets.items())[:6] if (cs:=numeric(f))]
    text=f"Je ne trouve pas « {shown} » dans ce classeur."
    text+=" Mesures disponibles · "+" · ".join(found)+"." if found else " Aucune mesure numérique disponible."
    return MissingMeasure(text)


def check_plans(question,sheets,plans):
    """Aggregates and thresholds proposed by the model."""
    clarify=any(p.operation=="clarify" for p in plans)
    chosen=[(p.source_sheet,p.column) for p in plans if p.operation in ("sum","avg","min","max") and p.column]
    if chosen or clarify:
        try:
            check(question,sheets,chosen,requested(question),{p.group_by for p in plans}-{None})
        except MissingMeasure:
            raise
        except ValueError:
            if not clarify:
                raise
    limits=[(p.source_sheet,x.column) for p in plans for x in p.filters if type(x.value) in (int,float)]
    limits+=[(p.source_sheet,p.filter_column) for p in plans if p.filter_column and type(p.value) in (int,float)]
    if limits:
        check(question,sheets,limits,thresholds(question))


def check_study(question,sheets,sheet,columns,axes=()):
    """Trends, comparisons and correlations."""
    check(question,sheets,[(sheet,c) for c in columns],requested(question,study=True),axes)
