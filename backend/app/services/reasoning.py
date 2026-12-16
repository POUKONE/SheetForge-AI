"""Read-only, grounded conversation tools. No user or model supplied code."""
import re
from statistics import median, correlation, StatisticsError
from math import isfinite
from .dialogue import norm, number
from .semantic import tokens, forms, has, match, execute, ZERO
from .query_engine import Plan, Condition

# Candidates must also exist in the uploaded file. Domain-specific meanings
# that could change the population are presented as choices, not assumed.
CONCEPTS = [
    (r"ont echoue|ayant echoue|recal[ée]e?s?|en echec|ont rate leur annee", "ajourne"),
    (r"ont reussi|ayant reussi", "admis"),
    (r"achevees?|acheves?|finalisees?|finalises?", "termine"),
    (r"retardees?|retardes?|hors delai", "en retard"),
    (r"annulations?", "annule"),
    (r"en panne", "en panne"),
    (r"impayees?|impayes?", "impaye"),
]


def note(title, lines, choices=None):
    return dict(worksheet=title,overview=lines,choices=choices or [],usage=ZERO,applied=False)


def strip_request(message):
    s=norm(message).strip()
    s=re.sub(r"^(?:(?:bonjour|salut|stp|s'il te plait|merci de|peux[- ]tu|pourrais[- ]tu|pouvez[- ]vous|je voudrais|j'aimerais|je veux|est[- ]ce que tu peux|me dire|me donner|savoir|dis[- ]moi|donne[- ]moi)[ ,]+)+","",s)
    s=re.sub(r"[, ]+(?:stp|merci|s'il (?:te|vous) plait)$","",s)
    return re.sub(r"\b(?:combien y a[- ]t[- ]il|combien est[- ]ce qu'il y a|on a combien|il y a combien)\b","combien",s)


def reformulate(sheets, message):
    s=strip_request(message)
    available={tokens(v):v for f in sheets.values() for labels in f.attrs['labels'].values() for v in labels}
    if "ont rate leur annee" in s and "ajourne" in available and sum("ID_Etudiant" in f for f in sheets.values())>=1:
        s=s.replace("de personnes ont rate leur annee","d’étudiants ont rate leur annee")
    for phrase,target in CONCEPTS:
        m=re.search(r"\b(?:"+phrase+r")\b",s)
        if not m or tokens(m[0]) in available:
            continue
        if re.search(r"\b(?:pas|jamais|sans|ne|non)\b|n'",s):
            break
        candidates=[v for w,v in available.items() if w in {target,target+"e"}]
        if len(candidates)==1:
            s=s[:m.start()]+candidates[0]+s[m.end():]
    return s


def cols(f,text):
    return [c for c in f if any(has(text,w) for w in forms(tokens(c)))]


def values(f,col):
    x=f[col].dropna().tolist()
    if not x or any(type(v) not in (int,float) or not isfinite(v) for v in x):
        raise ValueError(f"Il faut des valeurs numériques vérifiables pour {col}.")
    return x


def statistics(sheets,s):
    t=tokens(s)
    listing=re.fullmatch(r"(?:quelle? sont (?:toute? )?les|liste (?:moi )?(?:toute? )?les|affiche les|donne moi les) (.+)",t)
    pair=re.fullmatch(r"(?:(?:quelle est la |quel est le |y a t il (?:une? )?)?(?:correlation|lien|relation) entre )(.+?) et (.+)",t)
    stat=re.fullmatch(r"(?:(?:quel est le|quelle est la|calcule la|affiche la|fais une) )?(mediane|statistique|distribution|repartition|resume statistique|analyse descriptive) (?:de |des |du |d |par |pour )?(.+)",t)
    if not (listing or pair or stat):
        return None
    def clean(x):
        return re.sub(r"^(?:le |la |les |l |du |des |de |d )","",x)
    terms=pair.groups() if pair else [listing[1] if listing else stat[2]]
    options=[]
    for n,f in sheets.items():
        fields=[[c for c in f if clean(term) in forms(tokens(c))] for term in terms]
        if all(len(x)==1 for x in fields):
            options.append((n,f,[x[0] for x in fields]))
    if len(options)>1:
        raise ValueError("Plusieurs feuilles correspondent. Vérifie la mesure dans "+", ".join(n for n,_,_ in options)+".")
    if not options:
        if pair or stat:
            raise ValueError("Indique les intitulés exacts des colonnes. Cette analyse porte sur une feuille complète, sans filtre.")
        return None
    n,f,fields=options[0]
    c=fields[0]
    if listing or (stat and stat[1] in ('distribution','repartition')):
        if any(str(x).startswith('=') for x in f[c]):
            raise ValueError("Certaines formules ne sont pas résolues.")
        counts=f[c].value_counts()
        rows=[f"{len(counts)} valeurs distinctes de {c} · {len(f)} lignes · {int(f[c].isna().sum())} vides."]
        rows.extend(f"{str(v)[:90]} — {k} ({number(100*k/len(f))} %)" for v,k in counts.head(30).items())
        if len(counts)>30:
            rows.append("Les 30 valeurs les plus fréquentes sont affichées.")
        return note(n,rows)
    warnings=[f"{c} inclut {f.attrs['fallback'][c]} zéros de remplacement." for c in fields if c in f.attrs['fallback']]
    if pair:
        d=fields[1]
        if c==d:
            raise ValueError("Choisis deux mesures différentes.")
        complete=f[[c,d]].dropna()
        if len(complete)<3:
            raise ValueError("Moins de trois paires complètes. Corrélation non affichée.")
        try:
            r=correlation(values(complete,c),values(complete,d))
        except StatisticsError as e:
            raise ValueError("Une mesure constante empêche de calculer la corrélation.") from e
        if not isfinite(r):
            raise ValueError("Corrélation hors limites.")
        return note(n,[f"Corrélation de Pearson entre {c} et {d} sur {len(complete)} paires complètes · r = {r:.4f}.",
                       f"{len(f)-len(complete)} lignes incomplètes exclues. Une corrélation ne prouve pas une cause.",*warnings])
    x=values(f,c)
    return note(n,[f"Médiane de {c} · {number(median(x))}.",
                   f"Moyenne {number(sum(x)/len(x))} · minimum {number(min(x))} · maximum {number(max(x))}.",
                   f"{len(x)} valeurs numériques, {len(f)-len(x)} vides exclues.",*warnings])


def followup(sheets,prev,s):
    if not prev or prev.source_sheet not in sheets:
        return None
    name=prev.source_sheet
    f=sheets[name]
    if s in ("comment as-tu calcule","comment as tu calcule","explique le calcul","d'ou vient ce chiffre","quelle est ta source"):
        a=execute(sheets,name,prev,ZERO)
        return note(name,[a['label'],f"{a['matched']} lignes retenues sur {a['total']}.",*a['sources']])
    if not re.match(r"^(?:et |parmi eux|parmi elles|sur ces |uniquement |seulement )",s):
        return None
    if prev.operation not in ('count','distinct','avg','sum','min','max') or prev.compare_values:
        return None
    t=tokens(s)
    filters=list(prev.filters)
    if prev.filter_column:
        filters.append(Condition(column=prev.filter_column,comparison=prev.comparison,value=prev.value))
    if re.fullmatch(r"et (?:en pourcentage|en proportion|quel pourcentage)",t) and len(filters)==1 and filters[0].comparison=='=' and prev.operation=='count':
        return Plan(operation='rate',filters=filters,source_sheet=name,group_by=prev.group_by)
    subset=t.startswith(('parmi ','sur ces ','uniquement ','seulement '))
    if not subset:
        return None
    rest=re.sub(r"^(?:parmi (?:eux|elle)|sur ces (?:ligne|resultat)|uniquement|seulement) ?","",t)
    rest=re.sub(r"^(?:combien (?:sont |de )?|les |ceux qui sont |a |en |pour )+","",rest)
    matches=[]
    for c,labels in f.attrs['labels'].items():
        for v in labels:
            if tokens(v)==rest or (rest==tokens(c) and norm(v)=='oui'):
                matches.append((c,v))
    if len(matches)!=1:
        raise ValueError("Quel groupe veux-tu isoler dans le résultat précédent ? Indique une valeur exacte ou une colonne oui/non.")
    c,v=matches[0]
    if len(filters)>=4 or any(x.column==c and x.value!=v for x in filters):
        raise ValueError("Ce filtre est incompatible avec la sélection précédente. Reformule la question complète.")
    filters.append(Condition(column=c,comparison='=',value=v))
    if 'combien' in t and prev.operation not in ('count','distinct'):
        return Plan(operation='count',filters=filters,source_sheet=name)
    return prev.model_copy(update=dict(filters=filters,filter_column=None,value=None,comparison=None,group_by=None,limit=10,order='desc'))


def multi(sheets,selected,s):
    # Share the measure and grouping across a coordinated pair of operations.
    names={'somme':'sum','total':'sum','moyenne':'avg','minimum':'min','maximum':'max'}
    m=re.fullmatch(r"(?:calcule |affiche )?(?:le |la )?(somme|total|moyenne|minimum|maximum) et (?:le |la )?(somme|total|moyenne|minimum|maximum) (.+)",s)
    if not m:
        return None
    base=match(sheets,selected,"somme "+m[3])
    if not isinstance(base,Plan) or base.operation!="sum" or not base.column:
        raise ValueError("Précise une mesure commune, par exemple « somme et moyenne de Montant par Ville ».")
    plans=[base.model_copy(update={"operation":names[k]}) for k in m.groups()[:2]]
    a,b=plans
    x,y=[execute(sheets,p.source_sheet,p,ZERO) for p in plans]
    if x['groups']>len(x['rows']):
        raise ValueError("Plus de 50 groupes. Réduis le nombre de catégories pour cette comparaison.")
    mapping={r['group']:r['result'] for r in y['rows']}
    lines=[x['label']+" · "+y['label'],f"{x['matched']} lignes retenues sur {x['total']}."]
    fmt=lambda v: number(v) if v is not None else "indisponible"
    for r in x['rows']:
        g=r['group']
        lines.append(f"{g if g is not None else ('Groupe vide' if a.group_by else 'Ensemble')} — {m[1]} {fmt(r['result'])} · {m[2]} {fmt(mapping[g])}")
    return note(a.source_sheet,lines+x['sources'][1:])


def review(sheets,s):
    if not re.fullmatch(r"(?:combien (?:d[' ]etudiant(?:e)?s? |de personnes )?|nombre d[' ]etudiants? )(?:qui )?n'ont pas (?:eu|obtenu) la moyenne",s):
        return None
    options=[(n,c) for n,f in sheets.items() for c in f if tokens(c)=='moyenne generale']
    if len(options)!=1:
        raise ValueError("Quelle colonne de moyenne et quel seuil dois-je utiliser ?")
    n,c=options[0]
    return note(n,["Le seuil de 10 est-il celui que tu souhaites vérifier ?",
                   "Un étudiant sans note peut avoir une moyenne de remplacement égale à zéro. Choisis la population à compter."],
                ["Combien d’étudiants ont une moyenne inférieure à 10 ?",
                 "Moyenne générale inférieure à 10 avec notes uniquement"])


def observed(sheets,s):
    m=re.fullmatch(r"moyenne generale inferieure a (\d+(?:[.,]\d+)?) avec notes uniquement",s)
    if not m:
        return None
    options=[(n,c) for n,f in sheets.items() for c in f if tokens(c)=='moyenne generale']
    if len(options)!=1:
        raise ValueError("La colonne de moyenne est ambiguë.")
    n,c=options[0]
    f=sheets[n]
    missing=f.attrs['fallback_rows'].get(c,set())
    if not missing:
        raise ValueError("Le classeur ne permet pas de distinguer de manière certaine les zéros de remplacement.")
    x=values(f.loc[[i not in missing for i in f.attrs['excel_rows']]],c)
    limit=float(m[1].replace(',','.'))
    count=sum(v<limit for v in x)
    return note(n,[f"{count} moyennes sur {len(x)} sont inférieures à {number(limit)}.",
                   f"{len(missing)} zéros de remplacement exclus de {c}. Les véritables zéros restent inclus."])


def dispatch(sheets,selected,question,previous):
    s=strip_request(question)
    if re.match(r"^(?:supprime|efface|remplace|modifie|applique|augmente|change)\b",s):
        return note("Lecture seule",["Aucune donnée modifiée. Utilise la simulation pour examiner l’impact et valider une modification."])
    result=observed(sheets,s) or review(sheets,s) or followup(sheets,previous,s)
    if result:
        return result
    return benchmark(sheets,selected,s) or statistics(sheets,s) or multi(sheets,selected,s)


def verify(message,plan):
    """Reject model output that loses explicit constraints."""
    t=norm(message)
    if plan.operation=='clarify':
        return
    if re.search(r"\b(mediane|correlation|prevision|predire|ecart type|variance)\b",t):
        raise ValueError("Le calcul proposé ne permet pas de répondre à cette question.")
    if re.search(r"\b(pourcentage|proportion|taux)\b",t) and plan.operation!='rate':
        raise ValueError("Il manque le dénominateur du taux.")
    if re.search(r"\b(par|selon)\s+\w+",t) and not plan.group_by:
        raise ValueError("Le regroupement demandé manque au calcul.")
    filters=[(f.comparison,f.value) for f in plan.filters]
    if plan.filter_column:
        filters.append((plan.comparison,plan.value))
    for sign,value in re.findall(r"(>=|<=|>|<|au moins|au plus|plus de|moins de|superieure? a|inferieure? a)\s*(-?\d+(?:[.,]\d+)?)",t):
        op={'au moins':'>=','au plus':'<=','plus de':'>','moins de':'<'}.get(sign,sign)
        op='>' if sign.startswith('superieur') else '<' if sign.startswith('inferieur') else op
        if (op,float(value.replace(',','.'))) not in filters:
            raise ValueError("Le modèle a omis ou changé un seuil.")
    if re.search(r"\b(sans|sauf|hors|pas)\b",t) and not any(op=='!=' for op,_ in filters):
        raise ValueError("L’exclusion demandée est ambiguë. Précise la valeur à exclure.")


def benchmark(sheets,selected,s):
    """Compare group means to the overall mean, weighted by nonempty rows."""
    m=re.fullmatch(r"(?:compare |analyse |ecarts? de |quels? |quelles? )?(?:la |le |les )?(.+?) par (.+?) (?:par rapport a |a |avec )la moyenne (?:globale|generale|du fichier)",s)
    if not m:
        return None
    metric=re.sub(r"\b(?:moyenne? |moyen |moyenne de |moyenne du )","",m[1]).strip()
    metric=re.sub(r"^(?:de |du |des )","",metric)
    base=match(sheets,selected,f"somme de {metric} par {m[2]}")
    if not isinstance(base,Plan) or not base.group_by or not base.column or base.filters:
        raise ValueError("Quelle mesure et quel regroupement ? Exemple · compare Salaire par Equipe à la moyenne globale.")
    grouped=base.model_copy(update={"operation":"avg","limit":50})
    overall=grouped.model_copy(update={"group_by":None,"limit":10})
    name=base.source_sheet
    result=execute(sheets,name,grouped,ZERO)
    total=execute(sheets,name,overall,ZERO)['rows'][0]
    avg=total['result']
    if avg is None:
        raise ValueError("Aucune mesure numérique disponible.")
    lines=[f"Moyenne globale de {base.column} · {number(avg)} sur {total['rows']-total['missing']} valeurs. Chaque valeur a le même poids."]
    for r in result['rows']:
        g=r['group'] if r['group'] is not None else "(vide)"
        if r['result'] is None:
            lines.append(f"{g} · aucune valeur.")
            continue
        diff=r['result']-avg
        sign="+" if diff>0 else ""
        lines.append(f"{g} · {number(r['result'])} ({sign}{number(diff)} par rapport à la moyenne, {r['rows']-r['missing']} valeurs).")
    if len(result['rows'])<result['groups']:
        lines.append("Les 50 plus fortes moyennes sont affichées.")
    return note(name,lines+result['sources'][1:])
