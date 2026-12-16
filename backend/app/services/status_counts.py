"""Count explicit categories, including IF results backed by a bounded AVERAGEIF."""
import operator
import re
from collections import Counter, defaultdict
from decimal import Decimal
from functools import lru_cache

from openpyxl.utils import column_index_from_string, get_column_letter
from backend.app.services.dialogue import norm
from backend.app.services.formula_extractor import parse_conditional_formula
from backend.app.services.query_engine import Plan

OPS = {">=": operator.ge, "<=": operator.le, "=": operator.eq, "<>": operator.ne,
       ">": operator.gt, "<": operator.lt}
SHEET = r"('(?:[^']|'')+'|[\w.]+)!"
RANGE = SHEET + r"\$?([A-Z]{1,3})\$?(\d+):\$?\2\$?(\d+)"
AVG = re.compile(
    r"^=\s*(?:IFERROR|SIERREUR)\s*\(\s*(?:AVERAGEIF|MOYENNE\.SI)\s*\(\s*"
    + RANGE + r"\s*[,;]\s*\$?([A-Z]{1,3})\$?(\d+)\s*[,;]\s*"
    + SHEET + r"\$?([A-Z]{1,3})\$?(\d+):\$?\8\$?(\d+)"
    + r"\s*\)\s*[,;]\s*0(?:\.0+)?\s*\)$", re.I)


def words(s):
    return re.findall(r"[a-z0-9]+", norm(s))


def variants(label):
    return {label, label+"s", label+"e", label+"es"}


def _key(value):
    if isinstance(value, str) and value and not value.startswith("=") and not re.search(r"[*?~]",value):
        return value.casefold()
    if type(value) in (float,int):
        return value
    raise ValueError("Identifiant vide ou calculé. Impossible de vérifier la correspondance.")


def _col(name, frame):
    n = column_index_from_string(name.upper())-1
    if n < 0 or n >= len(frame.columns):
        raise ValueError("Référence de colonne hors de la feuille.")
    return n


def _evaluate(sheets, name, target):
    frame = sheets[name]
    sources = set()

    @lru_cache(maxsize=32)
    def lookup(source, keys, values, start, end):
        other = sheets[source]
        k, v = _col(keys,other), _col(values,other)
        totals, counts = defaultdict(Decimal), Counter()
        for line, row in zip(other.attrs["excel_rows"],other.itertuples(index=False,name=None)):
            if start <= line <= end and row[k] is not None and row[v] is not None:
                if type(row[v]) not in (int,float):
                    raise ValueError("La plage de moyennes contient une valeur non numérique ou une formule.")
                ident = _key(row[k])
                totals[ident] += Decimal(str(row[v]))
                counts[ident] += 1
        sources.add(f"{source}!{keys}{start}:{keys}{end}, {values}{start}:{values}{end}")
        return {key: total/counts[key] for key,total in totals.items()}

    for line,row in zip(frame.attrs["excel_rows"],frame.itertuples(index=False,name=None)):
        status = row[target]
        if isinstance(status,str) and not status.startswith("="):
            yield status, False, None, sources
            continue
        rule = parse_conditional_formula(status) if isinstance(status,str) else None
        if not rule:
            raise ValueError(f"{name}!{get_column_letter(target+1)}{line} : statut absent ou formule non prise en charge.")
        ref = re.fullmatch(r"([A-Z]+)(\d+)",rule["reference"].replace("$",""))
        if not ref or int(ref[2]) != line:
            raise ValueError("La condition doit viser la même ligne.")
        value = row[_col(ref[1],frame)]
        missing = False
        keycol = None
        if isinstance(value,str):
            m = AVG.fullmatch(value.strip())
            if not m or int(m[6])!=line or m[1]!=m[7] or m[3]!=m[9] or m[4]!=m[10]:
                raise ValueError(f"Je ne peux pas recalculer {name}!{ref[0]}. Vérifie sa formule et les plages.")
            source = m[1].strip("'").replace("''","'")
            if source not in sheets or int(m[3])<=sheets[source].attrs["header_row"] or int(m[4])<int(m[3]):
                raise ValueError("La plage de calcul est invalide.")
            keycol = _col(m[5],frame)
            averages = lookup(source,m[2],m[8],int(m[3]),int(m[4]))
            key = _key(row[keycol])
            missing = key not in averages
            value = averages.get(key,Decimal(0))
        elif type(value) in (int,float):
            value = Decimal(str(value))
        else:
            raise ValueError(f"Valeur non numérique dans {name}!{ref[0]}.")
        result = OPS[rule["operator"]](value,Decimal(str(rule["threshold"])))
        yield rule["true_value" if result else "false_value"], missing, keycol, sources


def count_status(sheets, selected, message, previous=None):
    text = " ".join(words(message))
    if (previous and previous.operation == "count" and previous.filter_column
            and "statut" in words(previous.filter_column) and previous.value
            and text.startswith("et par ") and not previous.filters):
        text = "nombre etudiants " + norm(str(previous.value)) + text[2:]
    tokens = set(text.split())
    students = bool(tokens & {"etudiant","etudiants","etudiante","etudiantes","eleve","eleves"})
    follow = text.startswith("et ") and previous and previous.operation=="count"
    if not follow and not tokens.intersection({"nombre","combien","effectif","compte","denombre","count","many"}):
        return None
    if not students and not follow and not tokens.intersection({"ajourne","ajournes","ajournee","ajournees","admis","admise","admises"}):
        return None
    candidates = []
    for name,frame in sheets.items():
        headers = [" ".join(words(c)) for c in frame.columns]
        ids = [i for i,c in enumerate(headers) if c in ("id etudiant","id eleve","matricule","student id")]
        if students and not ids and norm(name) not in ("etudiants","eleves","students"):
            continue
        for idx,col in enumerate(frame.columns):
            if not any(w in headers[idx].split() for w in ("statut","resultat","decision","status","admission")):
                continue
            labels = set()
            for item in frame[col]:
                if not isinstance(item,str):
                    continue
                if item.startswith("="):
                    rule = parse_conditional_formula(item)
                    if rule:
                        labels.update([rule["true_value"],rule["false_value"]])
                else:
                    labels.add(item)
            for label in labels:
                if len(words(label))==1 and variants(norm(label)) & tokens:
                    candidates.append((name,idx,label,ids))
    if not candidates:
        return None
    if len(candidates)!=1:
        raise ValueError("Plusieurs statuts correspondent. Indique un seul statut à compter.")
    name,idx,label,ids = candidates[0]
    frame = sheets[name]
    student_sheet = bool(ids) or norm(name) in ("etudiants","eleves","students")
    if not student_sheet:
        return None
    group = None
    if " par " in text:
        text, group_name = text.rsplit(" par ",1)
        group = next((c for c in frame.columns if " ".join(words(c))==group_name), None)
        if not group:
            raise ValueError("Indique la colonne de regroupement exacte, par exemple « par Filiere ».")
    allowed=set("quel quelle quels quelles est le la les l un une de des d du au en tout total nombre combien effectif compte denombre et etudiant etudiants etudiante etudiantes eleve eleves donne donner moi donnez me peux tu pourrais vous pouvez je veux souhaite savoir qui sont ont ete y a il t representent celui ceux statut academique stp merci s te plait".split())
    if set(text.split()) - allowed - variants(norm(label)):
        raise ValueError(f"J’ai repéré « {label} », mais une partie de la demande reste ambiguë. Essaie « Nombre d’étudiants {label} » ou ajoute « par Filiere ».")
    if not ids:
        raise ValueError("Je ne peux pas compter les étudiants distincts sans identifiant.")
    if len(ids) != 1:
        raise ValueError("Plusieurs identifiants possibles. Vérifie la colonne étudiant.")
    idcol = ids[0]
    keys = [_key(x) for x in frame.iloc[:,idcol]]
    if len(set(keys)) != len(keys):
        raise ValueError("Plusieurs lignes portent le même identifiant. Précise la période ou la règle de dédoublonnage.")
    hits, fallback = Counter(), 0
    sources = set()
    for pos,(actual,missing,keycol,sources) in enumerate(_evaluate(sheets,name,idx)):
        if keycol is not None and keycol != idcol:
            raise ValueError("La moyenne ne référence pas l’identifiant étudiant.")
        category = frame[group].iat[pos] if group else None
        if category is not None and type(category) not in (str,int,float):
            category = str(category)
        if isinstance(category,str) and category.startswith("="):
            raise ValueError("Choisis un regroupement sans formule.")
        hits[category] += int(actual == label)
        tracked=frame.attrs.get("fallback_rows",{})
        if len(tracked)==1 and "moyenne" in norm(next(iter(tracked))):
            missing=frame.attrs["excel_rows"][pos] in next(iter(tracked.values()))
        fallback += int(missing and actual == label)
    total = sum(hits.values())
    col = frame.columns[idx]
    percent = f"{100 * total / len(frame):.2f}".rstrip("0").rstrip(".").replace(".", ",")
    msg = f"Statut « {label} » pour {total} sur {len(frame)} étudiants ({percent} %)."
    if fallback:
        msg += (f" Parmi eux, {total-fallback} ont une moyenne calculée et {fallback} n’ont aucune note numérique dans la plage. "
                "La formule leur attribue 0. Vérifie ces dossiers avant de conclure.")
    plan = Plan(operation="count",filter_column=col,comparison="=",value=label,group_by=group,limit=50 if group else 10)
    return {"worksheet":name,"insight":msg,"label":f"{name} · {col} = {label}",
            "plan":plan.model_dump(),"matched":total,"total":len(frame),"groups":len(hits),
            "rows":[{"group":g,"result":n,"rows":n,"missing":0} for g,n in hits.most_common(50)],
            "engine":"Calcul local","status_count":True,"fallback_count":fallback,
            "sources":[f"{name} · {frame.columns[idcol]} · {col}",*sorted(sources)],
            "usage":{"api_calls":0,"total_tokens":0},"applied":False}
