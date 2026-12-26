"""Resolve a question against the workbook, then run bounded analytics."""
import re
from .intents import intent
from .vocabulary import forms, variants
from .dialogue import norm, number, explain
from .dashboard import derive
from .query_engine import Condition, Plan, run_query

ZERO={"api_calls":0,"total_tokens":0}
ALIASES={
    "statut academique":{"reussite":"admis","echec":"ajourne","ajournement":"ajourne","admission":"admis"},
    "resultat":{"validation":"valide"},
}
IGNORE=set("le la les un une de du des d et l y a il t on sont est ont en dans sur pour par avec dont qui quel quelle quels quelles combien nombre effectif total somme moyenne moyen valeur taux part proportion pourcentage donne moi tu peux me dire avoir je veux souhaite savoir calcule calculer affiche montre compte denombre au aux totale ce cette fichier dataset classeur feuille tableau ligne enregistrement differente different distincte distinct unique maximal maximale minimal minimale repartition tout plus moins eleve faible grand petit haut bas maximum minimum max min fort vide manquant absent cellule stp merci s te plait se trouve trouve ton notre existe what is the of how many average sum count number there are by".split())


def tokens(text):
    return ' '.join(x[:-1] if len(x)>3 and x.endswith('s') and x not in ('admis','cours','frais','mois','pays','plus','moins','dans') else x
                    for x in re.findall('[a-z0-9]+',norm(text)))


# Turns of phrase, after tokens(). Their « est » is a verb, not the region Est, and their « a » not a category A.
TURNS=re.compile(r"\b(?:avon nou|nou avon|avez vou|vou avez|j ai|ai je|on a|a t on|il y a|y a t il|y a|est ce qu(?:e|il|elle)?|c est)\b")


def asked(text):
    """The words of a question that may name a sheet, a column or a value."""
    text=TURNS.sub(' ',re.sub(r"\b(quel(?:le)?) est\b",r"\1",tokens(text)))
    return ' '.join(text.split())


def has(text,phrase):
    return bool(phrase and ' '+phrase+' ' in ' '+text+' ')


def summary(sheets):
    notes=[f"{len(sheets)} feuilles. Les lignes de feuilles différentes peuvent représenter des objets différents."]
    for name,f in sheets.items():
        notes.append(f"{name} · {len(f)} lignes · {', '.join(f.columns)}.")
        notes.append(f"{f.attrs['recomputed']} formules recalculées, {f.attrs['unsupported']} non résolues, {int(f.isna().sum().sum())} cellules vides, {int(f.duplicated().sum())} doublons exacts.")
        for other,key in f.attrs['links']:
            notes.append(f"{name} → {other} via {key}. Chaque ligne trouve une référence unique.")
        for c,n in f.attrs['fallback'].items():
            notes.append(f"{c} · {n} moyennes remplacées par zéro faute de valeurs numériques.")
    return dict(overview=notes,worksheet="Classeur entier",usage=ZERO,applied=False)


def match(sheets,selected,question):
    text=asked(question)
    op=intent(question)
    threshold=re.search(r'(>=|<=|>|<|=|au moins|au plus|plus de|moins de|superieur(?:e|es|s)? a|inferieur(?:e|es|s)? a|depasse)\s*(-?\d+(?:[.,]\d+)?)',norm(question))
    if threshold:
        sign=threshold[1]
        sign=('>' if sign.startswith(('superieur','plus de','depasse')) else '<' if sign.startswith(('inferieur','moins de')) else {'au moins':'>=','au plus':'<='}.get(sign,sign))
        text=asked(norm(question)[:threshold.start()]+' '+norm(question)[threshold.end():])
    ranking=re.fullmatch(r'top ([1-9]\d?) (?:des |de )?(.+?) (?:par|selon) (.+)',text)
    if ranking and int(ranking[1])<=50 and not has(text,'somme'):
        measure=ranking[3]
        if not re.search(r'\b(total|totale|moyenne|moyen|maximum|minimum|nombre)\b',measure):
            raise ValueError("Quel calcul faut-il classer ? Précise par exemple « top 3 des sites par consommation totale ».")
        ranked=match(sheets,selected,measure+' par '+ranking[2])
        if isinstance(ranked,Plan) and ranked.group_by:
            return ranked.model_copy(update={'limit':int(ranking[1])})
        return None
    if re.fullmatch(r'(?:quels sont les|quelles sont les|liste les|affiche les|donne moi les) .+',text):
        term=re.sub(r'^(?:quels sont les|quelles sont les|liste les|affiche les|donne moi les) ','',text)
        options=[(n,c) for n,f in sheets.items() for c in f if term in forms(tokens(c))]
        if len(options)==1:
            n,c=options[0]
            vals=sheets[n][c].dropna().unique()
            if any(str(v).startswith('=') for v in vals):
                raise ValueError(f"{c} contient des formules non résolues.")
            return dict(overview=[f"{len(vals)} valeurs distinctes dans {c}.",", ".join(str(v)[:90] for v in vals[:30]),"Affichage limité aux 30 premières." if len(vals)>30 else "Toutes les valeurs non vides sont affichées."],worksheet=n,usage=ZERO,applied=False)
    if re.search(r'\b(pourquoi|cause|prevoi\w*|modifie|supprime|remplace|augmente|simule|change|compare|top|ou|sauf|hors|entre|sans)\b',text):
        return None
    if op=='summary' and re.search(r'\b(fichier|classeur|dataset|donnee|feuille|colonne|synthese)\b',text) and 'cette feuille' not in text:
        return summary(sheets)
    if re.search(r'\b(taux|part|pourcentage|proportion)\b',text):
        op='rate'
    elif re.search(r'\b(distincte?|differente?|unique)\b',text):
        op='distinct'
    elif 'en moyenne' in text:
        op='avg'
    elif re.search(r'\b(combien|nombre|effectif|compte|many|repartition)\b',text) and not re.search(r'\b(vide|manquant|absent)\b',text):
        op='count'
    elif op=='count':
        return None
    elif has(text,"totale") or has(text,"total"):
        op="sum"
    if op not in ('rate','sum','count','avg','max','min','missing','distinct'):
        return None
    candidates=[]
    for name,f in sheets.items():
        entity=tokens(name)
        entity_hit=has(text,entity)
        identifiers=[c for c in f if tokens(c).startswith('id ') and has(text,tokens(c)[3:])]
        primary=[tokens(c)[3:] for c in f if tokens(c).startswith('id ') and f[c].is_unique and f[c].notna().all()]
        if any(has(text,k) for k in primary) and not entity_hit:
            entity=next(k for k in primary if has(text,k))
            entity_hit=True
        covered=set(entity.split()) if entity_hit else set()

        entity_id=None
        if len(identifiers)==1 and (not entity_hit or op=='distinct'):
            entity_id=identifiers[0]
            covered.update(tokens(entity_id).split()[1:])
        fields=[]
        filters=[]
        groups=[]
        remote={c:sheets[other] for other in [x[0] for x in [*f.attrs['links'],*f.attrs.get('aliases',[])]] if other in sheets
                for c in sheets[other] if c not in f}
        for c in [*f.columns,*remote]:
            key=tokens(c)
            names=forms(key)
            if entity_hit and key.endswith(' '+entity):
                # « clients par type » means Type_Client in the sheet Clients.
                short=key[:-len(entity)-1]
                if has(text,'par '+short) or has(text,'by '+short):
                    names.add(short)
            found=max((k for k in names if has(text,k)),key=len,default=None)
            vals=remote.get(c,f).attrs['labels'].get(c,[])
            if found and c in remote and not (has(text,"par "+found) or has(text,"by "+found)):
                continue
            if found:
                covered.update(found.split())
                if any(has(text,p+found) for p in ['par ','par la ','par le ','by ','selon ','quelle ','quel ']) and (has(text,'par') or has(text,'by') or has(text,'selon') or has(text,'plus')):
                    groups.append(c)
                elif set(map(norm,vals))=={'oui','non'} and op in ('count','rate') and not has(text,'oui'):
                    filters.append(Condition(column=c,comparison='=',value=next(v for v in vals if norm(v)==('non' if has(text,'non') else 'oui'))))
                    covered.add('non')
                else:
                    fields.append(c)
            for v in vals:
                word=tokens(v)
                if word in ('oui','non') and not found:
                    continue
                if word=='non' and any(a.column==c for a in filters):
                    continue
                labels=variants(word)
                labels.update(k for k,w in ALIASES.get(key,{}).items() if word==w)
                if word in ('admis','ajourne'):
                    labels.add('admise' if word=='admis' else 'ajournee')
                matched=next((k for k in labels if has(text,k)),None)
                if matched and (not found or matched!=found):
                    covered.update(matched.split())
                    filters.append(Condition(column=c,comparison='=',value=v))
        if op=='count' and not entity_hit and not entity_id and not filters and len(fields)==1 and not threshold and not groups and not (set(text.split())-covered-IGNORE):
            # One column may describe many rows of the same entity.
            if not any(type(v) in (float,int) for v in f[fields[0]].dropna()):
                candidates.append((2*len(covered)+int(name==selected),name,Plan(operation='distinct',column=fields[0],source_sheet=name)))
                continue
        if threshold and has(text,"ans") and not fields and "age" in [tokens(c) for c in f]:
            fields.append(next(c for c in f if tokens(c)=="age"))
            covered.add("ans")
        if threshold:
            numeric=[c for c in fields if c in f and all(type(x) in (float,int) for x in f[c].dropna())]
            if len(numeric)!=1 or op!="count":
                continue
            filters.append(Condition(column=numeric[0],comparison=sign,value=float(threshold[2].replace(",","."))))
        counted=None
        if op=='count' and entity_hit:
            # « magasins » names both the sheet Magasins and its column Magasin: one thing to count, not two.
            own=[c for c in fields if c in f and entity in forms(tokens(c))]
            if own and own==fields:
                fields=[]
                # Rows are the things counted when a column of theirs is a key. Otherwise count its values.
                if not any(has(tokens(c),entity) and f[c].is_unique and f[c].notna().all() for c in f):
                    counted=own[0]
        if len(groups)>1 or len(filters)>4 or len(set(a.column for a in filters))!=len(filters):
            continue
        if not (entity_hit or entity_id or fields or filters or groups):
            continue
        unknown=set(text.split())-covered-IGNORE
        if unknown:
            continue
        if ('par' in text.split() or 'by' in text.split()) and not groups:
            continue
        if op=='count' and not (entity_hit or entity_id or filters or groups):
            continue
        if op=='rate' and len(filters)!=1:
            continue
        effective=op
        if counted:
            effective='distinct'
            column=counted
        elif op in ('count','distinct') and entity_id and not fields:
            effective='distinct'
            column=entity_id
        elif op in ('avg','sum','min','max','distinct','missing'):
            if len(fields)!=1:
                continue
            column=fields[0]
        else:
            column=None
        if op=='count' and fields and not filters:
            continue
        if any(ch.isdigit() for ch in text) and not filters and not fields:
            continue
        if not entity_hit and not entity_id and not fields and any(x.column in remote for x in filters):
            continue
        score=10*int(entity_hit)+len(covered)*2+int(name==selected)-3*len(set(remote)&set(groups+[x.column for x in filters]))
        candidates.append((score,name,Plan(operation=effective,column=column,group_by=groups[0] if groups else None,
                                            filters=filters,source_sheet=name,limit=50 if groups else 10)))
    if not candidates:
        return None
    candidates.sort(key=lambda t:-t[0])
    if len(candidates)>1 and candidates[0][0]==candidates[1][0]:
        raise ValueError('Quelle feuille veux-tu utiliser ? '+', '.join(c[1] for c in candidates))
    return candidates[0][2]


def execute(sheets,name,plan,usage):
    frame=sheets[name]
    sources=[name]
    used={plan.column,plan.group_by,plan.filter_column,*[x.column for x in plan.filters]}-{None}
    computed={c:d for c in used if (d:=derive(frame,c))}
    needed=(used-set(computed))|{base for base,_ in computed.values()}
    for c in sorted(needed-set(frame.columns)):
        # Verified links, including those whose key has another name in the parent sheet.
        links=[(n,k,k) for n,k in frame.attrs['links'] if c in sheets[n]]
        links+=[x for x in frame.attrs.get('aliases',[]) if x[0] in sheets and c in sheets[x[0]]]
        if len(links)!=1 or c==plan.column:
            raise ValueError(f"Je ne peux pas rattacher {c} à {name} sans ambiguïté.")
        n,k,target=links[0]
        frame=frame.copy()
        frame[c]=frame[k].map(dict(zip(sheets[n][target],sheets[n][c]))).astype(object)
        sources.append(f"{n} via {k}")
    skipped=[]
    for c,(base,read) in sorted(computed.items()):
        frame=frame.copy(deep=False)
        keys=frame[base].map(read).astype(object)
        frame[c]=keys.where(keys.notna(),None)
        sources.append(f"{c.split(' · ')[0]} extrait de {base}")
        if n:=int(frame[c].isna().sum()):
            skipped.append(f"{n} ligne{'s' if n>1 else ''} sans date lisible dans {base}, hors du calcul.")
    if plan.operation=='rate':
        scope=[x for x in plan.filters if x.column in computed]
        targets=[x for x in plan.filters if x.column not in computed]
        if len(targets)!=1 or targets[0].comparison!='=' or plan.filter_column or plan.compare_values:
            raise ValueError("Indique un seul statut à mesurer pour ce taux.")
        target=targets[0]
        if target.value not in frame[target.column].values or any(str(x).startswith('=') for x in frame[target.column]):
            raise ValueError('Catégorie absente ou non calculée.')
        col='__share__'
        while col in frame:
            col+='_'
        frame=frame.copy()
        frame[col]=(frame[target.column]==target.value).astype(float)*100
        result=run_query(frame,plan.model_copy(update=dict(operation='avg',column=col,filters=scope)))
        result['label']=f"Part de {target.column} = {target.value} (%) sur "+(" et ".join(f"{x.column} = {x.value}" for x in scope) or "toutes les lignes")
        r=result['rows'][0]
        msg=(f"{r['group']} · " if plan.group_by else '')+f"{number(r['result'])} % ({round(r['result']*r['rows']/100)} sur {r['rows']})."
        result['status_count']=True
    else:
        result=run_query(frame,plan)
        msg=explain(result,plan) or ''
        if not plan.group_by and plan.operation=='count':
            msg=f"{result['matched']} lignes sur {len(frame)} dans « {name} » ({number(100*result['matched']/len(frame))} %)." 
            result['status_count']=True
    if skipped:
        sources.extend(skipped)
        msg=" ".join([msg,*skipped]).strip()
    for c,n in frame.attrs.get('fallback',{}).items():
        warning=f"Sur la feuille complète, {c} inclut {n} zéros faute de valeurs numériques."
        sources.append(warning)
        if c in used:
            msg=(msg+" "+warning).strip()
    if frame.attrs.get('unsupported'):
        sources.append(f"{frame.attrs['unsupported']} formules non résolues sur la feuille.")
    return dict(**result,insight=msg,worksheet=name,plan=plan.model_dump(),sources=sources,usage=usage,applied=False)
