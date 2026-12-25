"""Make a calculation respect the month, year or day named in the question.

The model may forget the period, or choose a wrong one. Python reads it in the
question and sets the filter itself. If it cannot, the calculation is refused.
"""
import re
from collections import namedtuple
from .dialogue import norm
from .dashboard import MONTH_OF, YEAR_OF, day_key, month_key
from .measures import MissingMeasure, OVER, UNITS
from .query_engine import Condition
from .semantic import has, tokens


class MissingPeriod(MissingMeasure):
    """The requested period cannot be isolated. Asking the model again would not help."""


Period=namedtuple("Period","year month day text")

FRENCH="janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre".split()
NAMES={w:i for words in (FRENCH,
    "january february march april may june july august september october november december".split(),
    "janv fevr mar avr mai juin juil aout sept oct nov dec".split(),
    "jan fev mars apr mai jun jul aug sep oct nov dec".split()) for i,w in enumerate(words,1)}
NAMES["feb"]=2
# Everyday words, or too short to be read as a month inside a sentence.
SPOKEN={w for w in NAMES if w not in ("may","mar","jan","jun","jul","sep","apr","aug")}
YEAR=r"(?:19|20)\d{2}"
MONTH="|".join(sorted(SPOKEN,key=len,reverse=True))
# « sept » is also the number seven.
MONTH=MONTH.replace("|sept|",rf"|(?:(?<=en )|(?<=de )|(?<=mois )|(?<=\d ))sept|sept(?=\.| {YEAR})|")
DATED=re.compile(rf"(?:(?<![\w/-])(?P<iy>{YEAR})-(?P<im>0[1-9]|1[0-2])(?:-(?P<id>\d{{2}}))?(?![\w-])"
                 rf"|(?<![\w/-])(?:(?P<sd>\d{{1,2}})/)?(?P<sm>0?[1-9]|1[0-2])/(?P<sy>{YEAR})\b"
                 rf"|(?<!\w)(?:(?P<d>[12]?\d|3[01])(?:er)? )?(?P<m>{MONTH})\b\.?(?:[ -](?:de )?(?P<y>{YEAR})\b)?"
                 rf"|(?<=in )(?P<may>may)\b(?: (?P<my>{YEAR})\b)?)")
ALONE=re.compile(rf"(?:\b(?:en|in|annee|an|exercice|year|during|courant|pour|de|sur|of|for|total|totale|moyen|moyenne)|\w{{3,}}s) ({YEAR})\b"
                 rf"(?![.,/-]?\d| ?(?:%|€|\$|(?:{'|'.join(sorted(UNITS,key=len,reverse=True))}|euros|heures|jours|litres|unites)\b))")
SPAN=r"mois|annees?|ans?|semaines?|trimestres?|semestres?|month|year|week|quarter"
RELATIVE=re.compile(rf"\b(?:(?:{SPAN}) (?:derniere?s?|passee?s?|precedente?s?|prochaine?s?|suivante?s?|en cours|courante?)"
                    rf"|(?:derniere?s?|prochaine?s?|last|this|previous|next) (?:\w+ )?(?:{SPAN})"
                    rf"|(?:ce|cet|cette) (?:{SPAN})"
                    rf"|(?:premier|1er|deuxieme|second|2e|2eme|troisieme|3e|3eme|quatrieme|4e|4eme|first|third|fourth) (?:trimestre|semestre|quarter)"
                    rf"|(?:trimestre|semestre) [1-4]|[tqs][1-4] {YEAR}|(?<=au )[tqs][1-4]|hier|aujourd'hui|yesterday|today)\b")
BEFORE=re.compile(r"\b(?:depuis|avant|apres|jusqu\w*|a partir|a compter|des|fin|debut|mi|hors|sauf|sans|excepte|since|before|after|until|except)"
                  r"[ '-](?:(?:le|la|les|l|mois|annee|de|du|d|en|au|a|fin|debut|debut de|et)[ '])*$")
MONTH_COLUMN={"mois","month","numero mois","num mois","no mois","mois numero"}
YEAR_COLUMN={"annee","year","exercice","an","annee civile"}


def parse(question):
    """Return the periods named in the question, and the wording that cannot be isolated."""
    text=norm(question)
    found=[]
    odd=None
    def add(y,m,d,match):
        nonlocal odd
        item=Period(int(y) if y else None,int(m) if m else None,int(d) if d else None,match[0].strip(" ."))
        if BEFORE.search(text[:match.start()]):
            odd=odd or text[BEFORE.search(text[:match.start()]).start():match.end()].strip(" .")
        if item[:3] not in [x[:3] for x in found]:
            found.append(item)
    for m in DATED.finditer(text):
        name=m["m"] or m["may"]
        add(m["iy"] or m["sy"] or m["y"] or m["my"],m["im"] or m["sm"] or NAMES.get(name and name.strip()),m["id"] or m["sd"] or m["d"],m)
    rest=DATED.sub(lambda m:"#"*len(m[0]),text)
    for m in ALONE.finditer(rest):
        # « plus de 2025 » is a threshold, not a year.
        if not re.search(rf"\b(?:{OVER}|a|egal|>|<|=)$",rest[:m.start(1)].strip()):
            item=re.compile(YEAR).search(text,m.start(1))
            add(m[1],None,None,item)
    relative=RELATIVE.search(rest)
    if relative:
        odd=odd or relative[0]
    # « janvier et fevrier 2026 » gives its year to both months, « janvier 2026 ... en 2026 » is one period.
    years={x.year for x in found if x.year}
    if len(years)==1:
        year=next(iter(years))
        whole=[x for x in found if x.month]
        if whole:
            unique={(year,x.month,x.day):x._replace(year=year) for x in whole}
            found=list(unique.values())
    return found,odd


def said(period,name):
    """Does a sheet, column or category name carry this period? Return the parts it covers."""
    words=tokens(re.sub(r"(?<=[a-zà-ÿ])(?=[A-Z0-9])"," ",str(name))).split()
    month=period.month and any(NAMES.get(w)==period.month for w in words)
    return bool(month),bool(period.year and str(period.year) in words)


def month_name(value):
    m=re.fullmatch(rf"([a-z]+)\.?(?:[ -/]?({YEAR}|\d{{2}}))?",norm(value)) if isinstance(value,str) else None
    if not m or m[1] not in NAMES:
        return None
    return NAMES[m[1]],(int(m[2]) if len(m[2])==4 else 2000+int(m[2])) if m[2] else None


def whole(value,low,high):
    try:
        n=float(value)
    except (TypeError,ValueError):
        return None
    return int(n) if n==int(n) and low<=n<=high else None


def sources(f):
    """Columns that place a row in time, by kind."""
    result={"date":[],"name":[],"number":[],"year":[]}
    for c in f:
        values=f[c].dropna()
        head=values.head(25)
        if not len(head):
            continue
        key=tokens(c)
        if sum(bool(month_key(v)) for v in head)>=.8*len(head):
            result["date"].append(c)
        elif all(month_name(v) for v in head):
            result["name"].append(c)
        elif key in MONTH_COLUMN and all(whole(v,1,12) for v in head):
            result["number"].append(c)
        elif key in YEAR_COLUMN and all(whole(v,1900,2100) for v in head):
            result["year"].append(c)
    return result


def shown(p):
    return " ".join(str(x) for x in (p.day,FRENCH[p.month-1].replace("fevrier","février").replace("aout","août").replace("decembre","décembre")
                                     if p.month else None,p.year) if x)


def typed(text,question):
    """Give the words back as they were typed, with their accents."""
    words={norm(w):w.lower() for w in re.findall(r"[^\W_]+",question)}
    return re.sub(r"[a-z0-9]+",lambda m:words.get(m[0],m[0]),text)


def pick_date(question,dates,p):
    """Several dates: the question must say which one, « livrées en février » or the column name."""
    text=tokens(question)
    # A birth date does not place an activity in time.
    if not re.search(r"\b(?:nee?s?|naissance|anniversaire|born|birth)\b",norm(question)):
        dates=[c for c in dates if not re.search("naissance|birth",tokens(c))]
    if len(dates)<2:
        return dates[0] if dates else None
    exact=[c for c in dates if has(text,tokens(c)) and tokens(c)!="date"]
    if len(exact)!=1:
        parts=lambda c:[w for w in tokens(c).split() if len(w)>3 and w not in ("date","jour","mois")]
        exact=[c for c in dates if any(w[:4]==x[:4] for w in parts(c) for x in text.split())]
    if len(exact)!=1:
        raise MissingPeriod(f"Quelle date utiliser pour {shown(p)} ? "+", ".join(dates)+". Ajoute son nom à ta question.")
    return exact[0]


def by_date(name,values,c,p):
    """Filter on one date column."""
    keys=[(v,month_key(v)) for v in values.dropna().unique()]
    keys=[(v,k) for v,k in keys if k]
    if not p.month:
        if str(p.year) not in {k[:4] for _,k in keys}:
            raise absent(name,p,{k[:4] for _,k in keys})
        return [Condition(column=YEAR_OF+c,comparison="=",value=str(p.year))]
    kept=[(v,k) for v,k in keys if int(k[5:])==p.month and p.year in (None,int(k[:4]))]
    if not kept:
        raise absent(name,p,{k for _,k in keys})
    years=sorted({k[:4] for _,k in kept})
    if len(years)>1:
        raise MissingPeriod(f"De quelle année ? « {shown(p)} » existe en "+", ".join(years)+f" dans {name}.")
    if not p.day:
        return [Condition(column=MONTH_OF+c,comparison="=",value=kept[0][1])]
    days=[v for v,_ in kept if (d:=day_key(v)) and int(d[-2:])==p.day]
    if len(days)!=1:
        raise MissingPeriod(f"Je ne peux pas isoler le {shown(p)} dans {name}. Demande le mois entier.")
    return [Condition(column=c,comparison="=",value=str(days[0]))]


def absent(name,p,available):
    known=available if isinstance(available,list) else sorted(available)
    text=", ".join(known) if len(known)<=6 else f"{known[0]} à {known[-1]}"
    return MissingPeriod(f"Aucune donnée pour {shown(p)} dans {name}. Périodes disponibles · {text}.")


def by_columns(name,f,found,p):
    """Separate month and year columns: Mois = Janvier, Annee = 2026."""
    column=(found["name"]+found["number"]+[None])[0]
    year=(found["year"]+[None])[0]
    rows=f
    result=[]
    if p.day or (p.month and column is None) or (not p.month and year is None):
        raise MissingPeriod(f"Je ne peux pas isoler {shown(p)} dans {name}. Cette feuille ne va pas jusqu’à ce niveau de détail.")
    if p.month:
        read=month_name if found["name"] else lambda v:(whole(v,1,12),None)
        parsed={v:read(v) or (None,None) for v in f[column].dropna().unique()}
        kept=[v for v,(m,y) in parsed.items() if m==p.month and (y is None or p.year in (None,y))]
        if not kept:
            raise absent(name,p,[shown(Period(y,m,None,"")) for y,m in sorted({(y or 0,m) for m,y in parsed.values() if m})])
        if p.year and year is None and any(parsed[v][1] is None for v in kept):
            raise MissingPeriod(f"{name} indique les mois sans leur année. Je ne peux pas confirmer {shown(p)}. Demande « {shown(p._replace(year=None))} » si l’année est certaine.")
        if len(kept)>1:
            raise MissingPeriod(f"« {shown(p)} » correspond à plusieurs valeurs de {column} · "+", ".join(map(str,kept[:6]))+". Précise la période.")
        value=kept[0]
        result.append(Condition(column=column,comparison="=",value=value if isinstance(value,(str,int,float)) else str(value)))
        rows=f[f[column]==value]
        if parsed[value][1]:
            return result
    if year:
        present={v:whole(v,1900,2100) for v in rows[year].dropna().unique()}
        kept=[v for v,y in present.items() if p.year in (None,y)]
        if not kept:
            raise absent(name,p,{str(y) for y in present.values()})
        if len(kept)>1:
            raise MissingPeriod(f"De quelle année ? « {shown(p)} » existe en "+", ".join(sorted(str(present[v]) for v in kept))+f" dans {name}.")
        value=kept[0]
        result.append(Condition(column=year,comparison="=",value=value if isinstance(value,str) else present[value]))
    return result


def covered(p,plan):
    """Remove from the period what the plan already carries through a name or a category."""
    names=[plan.source_sheet or "",plan.column or ""]
    names+=[x.value for x in plan.filters if x.comparison=="=" and isinstance(x.value,str) and month_key(x.value) is None
            and month_name(x.value) is None]
    month=any(said(p,n)[0] for n in names)
    year=any(said(p,n)[1] for n in names)
    return p._replace(month=None if month else p.month,year=None if year else p.year)


def excluded(items,plan,found):
    """« hors janvier » with Mois != Janvier, « janvier et fevrier » with two compared groups."""
    months={p.month for p in items}
    if len(items)==1 and any(x.comparison=="!=" and x.column in found["name"] and month_name(x.value)==(items[0].month,None)
                             for x in plan.filters):
        return True
    return (plan.group_by in found["name"] and None not in months and not any(p.year or p.day for p in items)
            and {(month_name(v) or (0,))[0] for v in plan.compare_values}==months)


def enforce(question,sheets,plan,previous=None):
    """Return the plan limited to the requested period, and the conditions added."""
    name=plan.source_sheet
    if plan.operation=="clarify" or name not in sheets:
        return plan,[]
    f=sheets[name]
    items,odd=parse(question)
    if odd and any(has(tokens(v),tokens(odd)) or has(tokens(odd),tokens(v)) and len(v)>1
                   for v in [plan.column or "",*[x.value for x in plan.filters if isinstance(x.value,str)]]):
        odd=None
    # A year already used as a number: « Annee = 2026 », « commande 2025 ».
    values=[x.value for x in plan.filters]+[plan.value]
    found=sources(f)
    items=[p for p in items if p.month or not any(type(v) in (int,float) and v==p.year for v in values)
           or any(x.column in found["year"] for x in plan.filters)]
    if not items and not odd:
        known={(x.column,x.value) for x in previous.filters} if previous else set()
        for x in plan.filters:
            if x.column in found["date"] and (x.column,x.value) not in known and norm(x.value) not in norm(question):
                raise ValueError(f"La question ne demande aucune période. Retire le filtre sur {x.column}.")
        return plan,[]
    if (odd or len(items)>1) and items and excluded(items,plan,found):
        return plan,[]
    if odd or len(items)>1:
        label=f"« {typed(odd,question)} »" if odd else " et ".join(shown(p) for p in items)
        raise MissingPeriod(f"Je calcule une seule période à la fois, un mois ou une année. Je ne peux pas isoler {label}. "
                            "Exemple · « en janvier 2026 ».")
    p=covered(items[0],plan)
    if not (p.month or p.year):
        return plan,[]
    dates=found["date"]
    carrier=None
    if not dates and not (found["name"] or found["number"] or found["year"]):
        # One sheet or one column per month.
        column=next((c for c in f if any(said(p,c))),None)
        sheet=next((n for n in sheets if n!=name and any(said(p,n))),None)
        if column or sheet:
            raise ValueError(f"Pour {shown(p)}, utilise la "+(f"colonne {column}." if column else f"feuille {sheet}."))
        parents=[(n,c) for n,_ in f.attrs.get("links",[]) for c in sources(sheets[n])["date"] if c not in f]
        dates=[c for _,c in parents]
        carrier=dict((c,n) for n,c in parents)
    c=pick_date(question,dates,p) if dates else None
    if c:
        added=by_date(name,f[c] if c in f else sheets[carrier[c]][c],c,p)
    elif found["name"] or found["number"] or found["year"]:
        added=by_columns(name,f,found,p)
    else:
        others=[n for n,g in sheets.items() if n!=name and any(sources(g).values())]
        text=f"Je ne peux pas limiter ce calcul à {shown(p)}. {name} ne contient aucune date exploitable."
        if others:
            text+=" Feuilles datées · "+", ".join(others[:5])+"."
        raise MissingPeriod(text)
    # The filter set here replaces any date filter proposed by the model.
    drop={x.column for x in added}|set(found["date"])|{k+d for k in (MONTH_OF,YEAR_OF) for d in dates}
    changes={"filters":[x for x in plan.filters if x.column not in drop]+added}
    if plan.filter_column in drop:
        changes.update(filter_column=None,comparison=None,value=None)
    return plan.model_copy(update=changes),added


def notice(question):
    """Warning for a general check that covers every date."""
    items,odd=parse(question)
    label=typed(odd,question) if odd else ", ".join(shown(p) for p in items)
    return f"Ces contrôles portent sur toutes les dates, sans se limiter à « {label} »." if label else None
