"""Scoped continuations. Recompute both sides of comparisons from the current workbook."""
import re
from collections import defaultdict

from ..agents.context_model import Local, Strict
from ..agents.provider import AIRefusal, hosted
from .context65 import enrich
from .dialogue import norm, number
from .dashboard import YEAR_OF, month_key, year_key
from .investigate import MONTHS
from .records import brief, safe
from .query_engine import Condition, Plan
from .semantic import execute, ZERO


OPS={"somme":"sum","total":"sum","sum":"sum","moyenne":"avg","average":"avg",
     "minimum":"min","maximum":"max"}
FOLLOW=r"^(?:et |and |what about |meme chose |idem |plutot |pour |en |par |compare avec |compare to |sans filtre|tous les mois)"
EXPLAIN={"pourquoi cette baisse","pourquoi cette hausse","explique cette variation",
         "pourquoi cet ecart","explique cette baisse","explique cette hausse","explique ce resultat","explique moi ce resultat","comment arrives tu a ce resultat",
         "comment as tu calcule ce resultat","explique le calcul","explain this result"}


class Reading(Strict):
    lead:int
    question:int


def clean(text):
    return " ".join(norm(text).replace("_"," ").replace("explique-moi","explique moi")
                    .replace("as-tu","as tu").replace("arrives-tu","arrives tu").split())


def clarify(text, choices=()):
    return brief("Précision nécessaire",[text],choices=choices,kind="clarify")


def prepare(sheets,report,name):
    f=sheets[name].copy(deep=False)
    roles={k:v["role"] for k,v in report["tables"][name]["columns"].items() if safe(k)}
    origins={}
    paths=defaultdict(list)
    for edge in report["links"]:
        if edge["sheet"]!=name or edge["status"]!="verified":
            continue
        parent=edge["parent"]
        for col,info in report["tables"][parent]["columns"].items():
            if col not in f and safe(col) and info["role"]=="dimension":
                paths[col].append(edge)
    for col,edges in paths.items():
        if len(edges)!=1:
            continue
        edge=edges[0]
        parent=sheets[edge["parent"]]
        keys=parent[edge["target"]]
        if keys.isna().any() or not keys.is_unique:
            continue
        mapped=f[edge["key"]].map(dict(zip(keys,parent[col]))).astype(object)
        f[col]=mapped.where(mapped.notna(),None)
        roles[col]="dimension"
        origins[col]=edge["label"]
    months={}
    for col,role in list(roles.items()):
        if role=="date":
            alias="Mois · "+col
            if alias not in f:
                f[alias]=f[col].map(month_key).astype(object)
                roles[alias]="mois"
                months[alias]=col
            # A previous answer may be limited to one year.
            if YEAR_OF+col not in f:
                f[YEAR_OF+col]=f[col].map(year_key).astype(object)
                roles[YEAR_OF+col]="annee"
    return f,roles,origins,months


def month_filter(text,f,months):
    match=re.fullmatch(r"(?:en |in |pour |au mois de |du mois de )?("+ "|".join(MONTHS)+r")(?: (\d{4}))?",text)
    iso=re.fullmatch(r"(?:en |in |pour )?(\d{4}-\d{2})",text)
    if not match and not iso:
        return None
    options=[]
    for col in months:
        for value in sorted(f[col].dropna().unique()):
            if (iso and iso[1]==value) or (match and int(value[-2:])==MONTHS.index(match[1])+1
                                        and (not match[2] or match[2]==value[:4])):
                options.append((col,value))
    if len(options)!=1:
        if not options:
            raise ValueError("Aucun mois correspondant dans cette feuille. Précise une période disponible.")
        raise ValueError("Plusieurs périodes correspondent. Précise le mois, l’année et si nécessaire la date de référence · "+
                         ", ".join(c+" = "+v for c,v in options[:6]))
    return options[0]


def selection(text,f,roles,months):
    """Consume only a complete category and/or month. Never ignore trailing constraints."""
    text=re.sub(r"^(?:(?:pour|dans|sur|au|a|for|in) )?(?:(?:le|la|les|the) )?","",text)
    conditions=[]
    tail=re.search(r"(?:^| )(?:en |in |au mois de )?(?:"+"|".join(MONTHS)+r")(?: \d{4})?$|(?:^| )(?:en |in )?\d{4}-\d{2}$",text)
    if tail:
        col,val=month_filter(tail[0].strip(),f,months)
        conditions.append(Condition(column=col,value=val,comparison="="))
        text=text[:tail.start()].strip()
    if text:
        candidates=[]
        explicit=[]
        for col,role in roles.items():
            if role not in ("dimension","référence","clé"):
                continue
            prefix=clean(col)+" "
            for value in f[col].dropna().unique():
                if not isinstance(value,str) or not value.strip() or value.startswith("="):
                    continue
                label=clean(value)
                if label==text:
                    candidates.append((col,value))
                if text in (prefix+label,prefix+"= "+label):
                    explicit.append((col,value))
        candidates=explicit or candidates
        if not candidates:
            return None
        if len(candidates)>1:
            raise ValueError("Plusieurs correspondances. Précise la colonne · "+
                             ", ".join(c+" = "+v for c,v in candidates[:5]))
        col,val=candidates[0]
        conditions.append(Condition(column=col,value=val,comparison="="))
    return conditions or None


def explain_checked(answer,hybrid):
    rows=answer["rows"]
    lead=rows[0]
    facts=[answer["label"]+" · "+(str(lead["group"])+" = " if answer["plan"]["group_by"] else "")+
           (number(lead["result"]) if lead["result"] is not None else "valeur indisponible"),
           f'{answer["matched"]} {"ligne retenue" if answer["matched"]==1 else "lignes retenues"} sur {answer["total"]} dans {answer["worksheet"]}.']
    if answer.get("baseline_filter"):
        facts=answer["commentary"]+["Ces chiffres mesurent un écart. Ils ne permettent pas à eux seuls d’en identifier la cause."]
    if answer["plan"]["group_by"]:
        facts.append(f'{len(rows)} groupes affichés sur {answer["groups"]}. Le premier résultat concerne uniquement son groupe.')
    if lead["missing"] and not answer.get("baseline_filter"):
        facts.append(f'{lead["missing"]} valeurs absentes dans le premier résultat.')
    checks=["Une même entité apparaît-elle sur plusieurs lignes ?",
            "Les filtres couvrent-ils toute la population que tu souhaites étudier ?"]
    if lead["missing"] and not answer.get("baseline_filter"):
        checks.append("Les valeurs absentes peuvent-elles modifier l’interprétation ?")
    if answer.get("baseline_filter"):
        checks=["Les deux sélections couvrent-elles le même périmètre et la même durée ?",
                "Le nombre de relevés a-t-il changé entre les deux sélections ?"]
    ai=Local(quick=True)
    try:
        # A hosted model writes the whole reply afterwards, see writer.speak.
        hybrid=hybrid and not hosted()
    except AIRefusal:
        pass
    result=ai.request(Reading,"Choisis le constat le plus utile pour expliquer le calcul dans lead et une question de contrôle dans question. Indices à partir de zéro.",
                      {"constats":facts,"questions":checks},90) if hybrid else None
    good=result and 0<=result.lead<len(facts) and 0<=result.question<len(checks)
    if good and not answer.get("baseline_filter"):
        facts.insert(0,facts.pop(result.lead))
    if good and answer.get("baseline_filter") and result.lead>=5 and result.lead<len(facts)-1:
        facts.insert(0,facts.pop(result.lead))
    answer["commentary"]=facts+["À vérifier · "+checks[result.question if good else 0]]
    answer["usage"]=ai.usage
    answer["reading_origin"]=ai.name+" · faits vérifiés" if good else "Explication locale"
    if hybrid:
        if result and not good:
            ai.diagnostic["status"]="invalid_index"
        answer["qwen_diagnostic"]=ai.diagnostic
        if not good:
            code=ai.diagnostic.get("status")
            answer["ai_notice"]={
                "timeout":f"{ai.name} n’a pas répondu dans le délai de lecture de {ai.diagnostic.get('timeout_s')} s.",
                "connection_error":"Connexion à "+("Ollama" if ai.name=="Qwen" else ai.name)+" impossible.",
                "http_error":"Ollama a renvoyé HTTP "+str(ai.diagnostic.get("http_status"))+".",
                "config":"Vérifie le modèle et l’adresse locale d’Ollama.",
                "token_limit":f"La réponse de {ai.name} est tronquée."
            }.get(code,f"Réponse de {ai.name} non vérifiable.")
            answer["ai_notice"]=ai.diagnostic.get("message") or answer["ai_notice"]

    return answer


class Suggestion(Strict):
    choice:int


def suggest(question,p,f,roles,months,hybrid):
    """Offer one grounded reformulation. A click is required before execution."""
    if not hybrid or len(question)>350 or not re.match(r"^(et |and |meme chose |plutot |idem |what about )",question):
        return None
    options=[]
    if p.column and p.operation in ("sum","avg","min","max"):
        options.extend(["Et la moyenne ?", "Et la somme ?", "Et le minimum ?", "Et le maximum ?"])
    for col,role in roles.items():
        if role=="dimension" and len(col)<70:
            options.append("Et par "+col+" ?")
            for value in f[col].dropna().unique():
                if isinstance(value,str) and 1<len(value)<65 and re.search(r"(?<!\w)"+re.escape(clean(value))+r"(?!\w)",question):
                    options.insert(0,"Et pour "+col+" = "+value+" ?")
    if len(months)==1:
        for i,month in enumerate(MONTHS,1):
            if re.search(r"\b"+month+r"\b",question):
                options.insert(0,"Et en "+month+" ?")
    options=options[:24]
    if not options:
        return None
    ai=Local(quick=True)
    choice=ai.request(Suggestion,
        "Choisis la reformulation la plus proche de la relance. Renvoie son indice à partir de zéro, ou -1 si aucune ne convient. Ne propose aucune modification de données.",
        {"relance":question,"operation":p.operation,"mesure":p.column,"choix":options},48)
    if choice and 0<=choice.choice<len(options):
        answer=clarify(ai.name+" propose cette lecture de ta demande. Est-ce bien le calcul à effectuer ?",[options[choice.choice]])
    else:
        answer=clarify("Quel élément veux-tu changer dans le dernier calcul ? Précise une valeur, une mesure ou un mois.")
    answer["usage"]=ai.usage
    return answer


def continue_chat(sheets,report,question,previous,preferred,hybrid,baseline_filter=None):
    text=clean(question)
    explain=text in EXPLAIN
    if explain and ("baisse" in text or "hausse" in text or "variation" in text or text=="pourquoi cet ecart") and not baseline_filter:
        return clarify("Lance d’abord une comparaison entre deux résultats pour vérifier cette variation.")
    follow=bool(previous and (explain or re.match(FOLLOW,text)))
    comparison=bool(re.match(r"^compare (avec|to) ",text))
    try:
        if follow:
            p=Plan.model_validate_json(previous)
            if p.filter_column is None and (p.comparison is not None or p.value is not None):
                return clarify("Filtre incomplet. Recommence le calcul.")
            if p.operation not in {"sum","avg","min","max","count","distinct","missing"} or p.compare_values:
                return None
            name=p.source_sheet or preferred
            if name not in sheets:
                return None
            f,roles,origins,months=prepare(sheets,report,name)
            if p.filter_column:
                p.filters.insert(0,Condition(column=p.filter_column,comparison=p.comparison,value=p.value))
                p.filter_column=p.comparison=p.value=None
            old=p.model_copy(deep=True)
            tail=re.sub(r"^(?:et |and |what about |meme chose |idem |plutot |compare avec |compare to )","",text)
            op=re.sub(r"^(?:la |le |the )","",tail)
            replacement=re.fullmatch(r"("+ "|".join(OPS)+r") (?:de |du |of |des |d')?(.+)",op)
            if explain:
                pass
            elif replacement and not comparison:
                columns=[c for c,r in roles.items() if r=="mesure" and clean(c)==replacement[2]]
                if len(columns)!=1:
                    return clarify("Quelle mesure de "+name+" souhaites-tu utiliser ? "+", ".join(c for c,r in roles.items() if r=="mesure")[:220])
                p.operation=OPS[replacement[1]]
                p.column=columns[0]
            elif not comparison and tail in ("sans filtre","sans filtres","sans aucun filtre"):
                p.filters=[]
            elif not comparison and tail in ("tous les mois","toutes les periodes"):
                p.filters=[c for c in p.filters if c.column not in months]
            elif not comparison and op in OPS and p.column:
                p.operation=OPS[op]
            elif not comparison and tail.startswith(("par ","by ")):
                key=tail.split(" ",1)[1]
                cols=[c for c in roles if clean(c)==key or (key=="mois" and c in months)]
                if len(cols)!=1:
                    return clarify("Quel regroupement souhaites-tu ? "+", ".join(list(roles)[:8]))
                p.group_by=cols[0]
            else:
                changes=selection(tail,f,roles,months)
                if not changes:
                    if re.search(r"\b(modifie|supprime|remplace|efface|ajoute|delete|update)\b",tail):
                        return clarify("Le chat consulte les données en lecture seule. Utilise Fiches pour vérifier puis confirmer une modification.")
                    if any(c.column in months for c in p.filters) or re.match(r"^(et |and |meme chose |idem |plutot |what about )",text):
                        suggestion=suggest(text,p,f,roles,months,hybrid)
                        if suggestion:
                            return suggestion
                    if any(c.column in months for c in p.filters) or comparison:
                        return clarify("Je ne peux pas isoler ce filtre. Précise le nom de la colonne et sa valeur, ou le mois et l’année.")
                    return None
                keys={c.column for c in changes}
                if comparison and (p.group_by or len(keys)!=1 or not any(c.column in keys and c.comparison=="=" for c in p.filters)):
                    return clarify("Pour comparer, pars d’un résultat sans regroupement et remplace une seule valeur du même filtre.")
                if any(c.column in keys and c.comparison!="=" for c in p.filters):
                    return clarify("Un filtre de comparaison existe sur cette colonne. Précise le nouveau calcul complet.")
                p.filters=[c for c in p.filters if c.column not in keys]+changes
                if p.group_by in keys:
                    p.group_by=None
                    p.limit,p.order=10,"desc"
        else:
            match=re.fullmatch(r"(?:(?:quelle est|quel est|donne moi|calcule) )?(?:la |le )?("+ "|".join(OPS)+r") (?:de |du |of |des |d'|de l')?(.+)",text)
            if not match:
                return None
            body=re.sub("^l'","",match[2])
            candidates=[(n,c) for n,t in report["tables"].items() for c,info in t["columns"].items()
                        if info["role"]=="mesure" and safe(c) and body.startswith(clean(c)+" ")]
            if len(candidates)!=1:
                return None
            name,column=candidates[0]
            if preferred and preferred!=name and column in sheets[preferred]:
                return None
            f,roles,origins,months=prepare(sheets,report,name)
            filters=selection(body[len(clean(column)):].strip(),f,roles,months)
            if not filters:
                return None
            p=Plan(source_sheet=name,operation=OPS[match[1]],column=column,filters=filters)
        p.source_sheet=name
        used={p.column,p.group_by,*[c.column for c in p.filters]}-{None}
        if not used.issubset(roles) or p.column in origins or len(p.filters)>4:
            return clarify("Le contexte ne correspond plus aux colonnes vérifiées. Reformule la question complète.")
        def compute(plan):
            result=execute({**sheets,name:f},name,plan,ZERO)
            for col in sorted(used):
                if col in origins:
                    result["sources"].append(origins[col])
                if col in months:
                    result["sources"].append("Mois extrait de "+name+"."+months[col])
            return result
        answer=compute(p)
        if explain and baseline_filter and follow:
            original=Condition.model_validate_json(baseline_filter)
            matches=[c for c in p.filters if c.column==original.column]
            if (p.group_by or len(matches)!=1 or matches[0].comparison!="=" or
                    original.comparison!="=" or original.value==matches[0].value):
                return clarify("La comparaison a changé. Relance la comparaison avant de demander une explication.")
            old.filters=[original if c.column==original.column else c for c in old.filters]
            comparison=True
        if comparison and follow:
            before=compute(old)
            a,b=before["rows"][0]["result"],answer["rows"][0]["result"]
            if a is None or b is None:
                return clarify("Une des deux sélections ne contient aucune valeur exploitable.")
            delta=b-a
            percent=" ("+number(100*delta/a)+" %)" if a>0 else ""
            prior=[c for c in old.filters if c not in p.filters]
            if len(prior)==1:
                answer["baseline_filter"]=prior[0].model_dump()
            answer["commentary"]=[before["label"]+" · "+number(a),answer["label"]+" · "+number(b),
                                  "Écart du second résultat par rapport au premier · "+number(delta)+percent]
            if explain and (("baisse" in text and delta>=0) or ("hausse" in text and delta<=0)):
                answer["commentary"].append("Le sens de variation demandé ne correspond pas aux chiffres observés.")
            if explain:
                answer["commentary"].append("Calcul · "+number(b)+" − "+number(a)+" = "+number(delta)+
                    (". Variation · "+number(delta)+" ÷ "+number(a)+" × 100 = "+number(100*delta/a)+" %." if a>0
                    else ". Taux non calculé car le résultat initial est nul ou négatif."))
                answer["commentary"].append(f'Lignes retenues · {before["matched"]} puis {answer["matched"]}.')
            answer["reading_origin"]="Comparaison vérifiée"
        if explain and answer.get("baseline_filter"):
            try:
                enrich(answer,before,f,old,p,roles,months)
            except (ValueError,TypeError,KeyError,ArithmeticError):
                answer["commentary"].append("Contexte complémentaire incomplet. Vérifie les colonnes et les filtres.")
        if explain:
            return explain_checked(answer,hybrid)
        return answer
    except (ValueError,TypeError,KeyError,ArithmeticError) as exc:
        return clarify(str(exc) if type(exc) is ValueError and len(str(exc))<310 else
                       "Peux-tu préciser la mesure, la période ou la catégorie à modifier ?")
