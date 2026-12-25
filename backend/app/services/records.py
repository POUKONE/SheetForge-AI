"""Verifiable entity and record exploration. All row content stays local."""
import json
import re
from math import isfinite
from statistics import mean
from .dialogue import norm, number
from .semantic import tokens, has, ZERO, match
from .query_engine import Plan
from .measures import warning
from .periods import notice as period_notice

IDENTITY = {"matricule","identifiant","id","code","reference","ref","commande","numero","dossier","facture","ticket","sku"}
NAMES = {"nom","prenom","nom complet","raison sociale","client","entreprise","produit","machine","projet","societe","fournisseur","name","customer","employe","patient","site","article","libelle"}
GROUPS = {"equipe","service","region","departement","categorie","filiere","ville","groupe","segment","site","classe","type","agence","pays","category","team"}
ALERTS = {"rattrapage","echec","retard","en retard","impaye","impayee","annule","annulee","en panne","bloque","bloquee","rejete","rejetee","non conforme","ajourne","rupture","en rupture","incident","failed","late","overdue"}
PRIVATE = re.compile(r"password|mot de passe|secret|token|api key|cle api|iban|carte bancaire|numero securite|courriel|email|telephone|adresse")
WRITE = re.compile(r"\b(modifie|modifier|change|applique|supprime|efface|ajoute|remplace|envoie|exporte|augmente|delete|update|remove)\b")


def identity(c):
    k=tokens(c)
    return k in IDENTITY or k.startswith(("id ","code ","ref ","numero ","identifiant ")) or k.endswith(" id")


def safe(c):
    return not PRIVATE.search(tokens(c))


PERSONAL=re.compile(r"\b(nom|prenom|name|patient|client|customer|employe|salarie|eleve|etudiant|personne|contact|mobile|birth|naissance|commentaire|texte|description|note libre|matricule|responsable|manager|vendeur|commercial|conducteur|chauffeur|medecin|technicien|agent|interlocuteur|signataire|auteur|collaborateur|utilisateur|user|beneficiaire|titulaire|locataire|proprietaire|gerant|directeur)\b")
THING=re.compile(r"\b(produit|site|article|machine|projet|service|ville|magasin|feuille|departement|region|categorie|matiere|cours|equipement|product|type|segment)\b")


def personal(c):
    """Column that may name or describe a person, judged by its title. Its values are never sent to a hosted model."""
    k=tokens(re.sub(r"(?<=[a-zà-ÿ])(?=[A-Z])"," ",str(c)))
    return not safe(c) or bool(PERSONAL.search(k)) and not THING.search(k)


def numeric(v):
    return type(v) in (float,int) and isfinite(v)


def show(v):
    if v is None:
        return "vide"
    if isinstance(v,str) and v.startswith("="):
        return "formule non résolue"
    return number(v) if numeric(v) else str(v)[:140]


def ref(n,f,i):
    return f"{n} · ligne {f.attrs['excel_rows'][i]}"


def brief(title,lines,choices=(),focus=None,kind="explore"):
    return dict(worksheet=title,overview=lines,choices=list(choices)[:6],usage=ZERO,
                applied=False,focus=focus,kind=kind)


def row_summary(f,i,limit=6):
    row=f.iloc[i]
    cols=[c for c in f if safe(c) and row[c] is not None]
    cols.sort(key=lambda c:0 if tokens(c) in ("nom cours","montant","note finale","resultat","statut","produit","date","etat","client","avis","ca") else 1)
    return " · ".join(f"{c} = {show(row[c])}" for c in cols[:limit])


def choices_for(sheets,selected):
    f=sheets[selected]
    options=["Résume ce fichier","Analyse les anomalies"]
    for c in f:
        if safe(c) and not identity(c) and 1<len(f.attrs['labels'].get(c,[]))<=30:
            options.append("Répartition par "+c)
            break
    return options


def assist(sheets,selected,s,offline=False):
    candidates=[]
    for n,f in sheets.items():
        fields=[c for c in f if safe(c) and has(tokens(s),tokens(c))]
        if fields:
            candidates.append(f"{n} · {', '.join(fields[:5])}")
    lead=("Le modèle local est indisponible. Je peux toujours consulter les fiches et les données du classeur."
          if offline else "Je ne peux pas établir ce résultat avec les informations disponibles.")
    lines=[lead,*candidates[:3]]
    if not candidates:
        lines.append("Feuilles disponibles · "+", ".join(sheets))
    lines.append("Veux-tu examiner une fiche précise, un groupe ou une mesure ? Pour une fiche, indique son nom ou son identifiant.")
    return brief("Précisons la demande",lines,choices_for(sheets,selected),kind="clarify")


def diagnostic(sheets):
    lines=[]
    for n,f in sheets.items():
        if not len(f):
            continue
        blanks=f.isna().sum()
        duplicates=int(f.duplicated().sum())
        issues=[]
        if duplicates:
            issues.append(f"{duplicates} répétitions exactes après la première occurrence. Vérifie la clé avant toute suppression.")
        for c in blanks.nlargest(2).index:
            if blanks[c] and safe(c):
                issues.append(f"{c} · {blanks[c]} valeurs vides.")
        for c,k in f.attrs["fallback"].items():
            issues.append(f"{c} · {k} moyennes remplacées par zéro. Vérifie les données sources avant toute décision.")
        if f.attrs["unsupported"]:
            issues.append(f"{f.attrs['unsupported']} formules non résolues.")
        for c in f:
            if identity(c) or not safe(c) or f[c].nunique()<5:
                continue
            x=f[c].dropna()
            if len(x)<8 or not all(numeric(v) for v in x):
                continue
            low,high=x.astype(float).quantile([.25,.75])
            span=high-low
            if span<=0:
                continue
            out=x[(x<low-1.5*span)|(x>high+1.5*span)]
            if len(out):
                issues.append(f"{c} · {len(out)} valeurs atypiques, dont {ref(n,f,out.index[0])} ({show(out.iloc[0])}).")
                break
        lines.append(f"{n} · {len(f)} lignes. "+(" ".join(issues) or "Aucun signal détecté par ces contrôles."))
    lines.append("Le repérage statistique signale la première mesure atypique par feuille, au-delà de 1,5 écart interquartile des quartiles. Une valeur atypique peut être légitime.")
    return brief("Points à vérifier",lines)


def priorities(sheets):
    """Prioritize checks using observable statuses, not a guessed business rule."""
    signals=[]
    for n,f in sheets.items():
        for c in f:
            if not safe(c) or identity(c) or not re.search(r"statut|etat|status|resultat|decision|incident|panne|retard|impaye",tokens(c)):
                continue
            affected=[i for i in f.index if c in alerts(f,i)]
            if not affected:
                continue
            top=f.loc[affected,c].value_counts()
            labels=", ".join(f"{str(v)[:60]} ({count})" for v,count in top.head(3).items())
            line=(f"{n} · {len(affected)} lignes sur {len(f)} à examiner dans {c} · {labels}. "
                  f"Commence par {ref(n,f,affected[0])}.")
            gaps=f.attrs.get("fallback",{})
            if gaps:
                line+=" Vérifie aussi les zéros de remplacement avant de décider."
            signals.append((len(affected),line,n,f.attrs['excel_rows'][affected[0]]))
    if not signals:
        a=diagnostic(sheets)
        a["overview"].insert(0,"Aucun statut d’alerte reconnu. Vérifie d’abord les données incomplètes et les valeurs atypiques.")
        return a
    signals.sort(key=lambda t:-t[0])
    lines=["Ordre proposé par nombre de lignes signalées. Les mêmes dossiers peuvent apparaître plusieurs fois."]
    lines.extend(v[1] for v in signals[:6])
    lines.append("Confirme la signification des statuts et l’urgence métier avant toute action.")
    return brief("Contrôles prioritaires",lines,[f"Fiche ligne {r} de {n}" for _,_,n,r in signals[:5]]+["Analyse les anomalies"])


def explore(sheets):
    lines=[]
    for n,f in sheets.items():
        keys=[c for c in f if identity(c) and f[c].is_unique and f[c].notna().all() and len(f)]
        parts=[f"{n} · {len(f)} lignes"]
        if keys:
            parts.append("identifiant unique possible "+", ".join(keys[:2]))
        for parent,key in f.attrs['links']:
            parts.append(f"{key} relie cette feuille à {parent} ({f[key].nunique()} références distinctes)")
        lines.append(" · ".join(parts)+".")
        for c in f:
            if not safe(c) or identity(c):
                continue
            if tokens(c) not in NAMES and 1<len(f.attrs["labels"].get(c,[]))<=15:
                counts=f[c].value_counts()
                lines.append(f"{c} · {counts.index[0]} figure parmi les valeurs les plus fréquentes ({counts.iloc[0]} lignes sur {len(f)}).")
                break
    lines.append("Une même entité peut apparaître sur plusieurs lignes. Pour voir ses enregistrements, demande sa fiche par identifiant.")
    return brief("Lecture du classeur",lines,["Quels sont les contrôles prioritaires ?","Analyse les anomalies","Résume ce fichier"])


def locate(sheets,s):
    # Literal identifier boundaries prevent ETU-002 matching ETU-0025.
    words=set(re.findall(r"[\w]+(?:[./-][\w]+)*",s))
    best={}
    for n,f in sheets.items():
        parent_keys={k for _,k in f.attrs["links"]}
        for c in f:
            key=tokens(c)
            if c in parent_keys or not safe(c) or (not identity(c) and key not in NAMES and not key.startswith("nom ")):
                continue
            lookup_id=identity(c)
            for i,v in enumerate(f[c]):
                if v is None or str(v).startswith('='):
                    continue
                label=norm(v)
                if not label or len(label)>120:
                    continue
                if label not in words and (" " not in label or " "+label+" " not in " "+s+" "):
                    continue
                if (label.isnumeric() or len(label)<2) and not re.search(r"fiche|numero|identifiant|reference|commande|dossier|facture|ticket|ligne|\bid\b",s):
                    continue
                if not lookup_id and (len(label)<3 or label in ("les","des","est","par","que","sur","une","non","oui","pour","avec")):
                    continue
                score=(3 if lookup_id and c not in parent_keys else 2 if lookup_id else 1)
                best[(n,i)]=max(best.get((n,i),(0,0)),(score,len(label)))
        pair={tokens(c):c for c in f if tokens(c) in ('nom','prenom')}
        if len(pair)==2:
            for i,(a,b) in enumerate(zip(f[pair['nom']],f[pair['prenom']])):
                if a and b and any(' '+norm(x)+' ' in ' '+s+' ' for x in (f"{a} {b}",f"{b} {a}")):
                    best[n,i]=(2,len(str(a))+len(str(b)))
    if not best:
        return []
    rank=max(x[0] for x in best.values())
    return [k for k,v in best.items() if v[0]==rank]


def links(sheets,n,i):
    record=sheets[n].iloc[i]
    for child,f in sheets.items():
        for parent,k,target in f.attrs.get("aliases",[]):
            if parent==n:
                yield child,k,list(f.index[f[k]==record[target]])
        for parent,k in f.attrs['links']:
            if parent==n:
                yield child,k,list(f.index[f[k]==record[k]])


def alerts(f,i):
    row=f.iloc[i]
    return [c for c in f if safe(c) and (tokens(row[c]) in ALERTS or
            (tokens(c) in ("panne","retard","incident","impaye") and norm(row[c])=="oui"))]


def compare(sheets,n,i,s,focus):
    f=sheets[n]
    row=f.iloc[i]
    groups=[c for c in f if safe(c) and not identity(c) and row[c] is not None and
            (tokens(c) in GROUPS or c in f.attrs['labels']) and f[c].nunique()>1]
    explicit=[c for c in groups if has(tokens(s),tokens(c))]
    if len(explicit)>1:
        return brief("Groupe de référence",["Choisis une seule colonne de comparaison."],
                     ["Compare par "+c for c in explicit],focus)
    if explicit:
        group=explicit[0]
    elif re.search("tous les autres|ensemble|global|toute la feuille",s):
        group=None
    else:
        choices=["Compare par "+c for c in groups if tokens(c) in GROUPS]
        return brief("Groupe de référence",["Avec quel groupe veux-tu comparer cette fiche ?"],
                     choices[:5]+["Compare avec tous les autres"],focus)
    peers=f.drop(index=i)
    if group:
        peers=peers[peers[group]==row[group]]
    base=f"{group} = {show(row[group])}" if group else "feuille entière"
    lines=[f"{ref(n,f,i)} · {len(peers)} autres lignes ({base}). La fiche sélectionnée est exclue des moyennes."]
    metrics=[c for c in f if safe(c) and not identity(c) and numeric(row[c])]
    requested=[c for c in metrics if has(tokens(s),tokens(c))]
    for c in (requested or metrics)[:8]:
        x=peers[c].dropna()
        if not len(x) or not all(numeric(v) for v in x):
            continue
        avg=mean(x)
        delta=row[c]-avg
        lines.append(f"{c} · {show(row[c])} contre {number(avg)} en moyenne sur {len(x)} valeurs. Écart {'+' if delta>0 else ''}{number(delta)}.")
        if f.attrs['fallback'].get(c):
            lines.append(f"{c} · la feuille contient des zéros de remplacement. Vérifie les valeurs manquantes.")
    if len(lines)==1:
        lines.append("Aucune mesure numérique commune exploitable pour ce groupe.")
    return brief("Comparaison",lines,["Montre sa fiche","Ses enregistrements"],focus)


def entity(sheets,n,i,s):
    f=sheets[n]
    focus={"sheet":n,"row":f.attrs['excel_rows'][i]}
    related=list(links(sheets,n,i))
    if re.search(r"compar|situe|par rapport",s):
        return compare(sheets,n,i,s,focus)
    problems=bool(re.search(r"difficul|probleme|alerte|retard|risque|faible|echec|rattrapage|anomal|pourquoi|incident|impaye",s))
    details=bool(re.search(r"enregistrement|historique|transaction|ses notes|ses ventes|ses commandes|ses achat|details lies",s))
    lines=[ref(n,f,i)]
    if not (problems or details):
        requested=[c for c in f if safe(c) and not identity(c) and
                   (has(tokens(s),tokens(c)) or (len(tokens(c).split())>1 and has(tokens(s),tokens(c).split()[0]) and tokens(c).split()[0] not in ("nom","date","nb")))]
        if not requested and re.search(r"^(?:quel|quelle|quels|quelles) (?:est|sont) (?:sa|son|ses) ",s):
            return brief("Champ à préciser",["Je ne retrouve pas cette information dans la fiche. Champs disponibles · "+", ".join(c for c in f if safe(c))],
                         ["Montre sa fiche","Ses enregistrements"],focus)
        fields=requested or [c for c in f if safe(c)]
        lines.extend(f"{c} · {show(f.at[i,c])}" for c in fields[:24])
        if len(fields)>24:
            lines.append("Les 24 premiers champs sont affichés.")
    else:
        for c in alerts(f,i):
            lines.append(f"{c} · {show(f.at[i,c])}.")
    for c,rows in f.attrs["fallback_rows"].items():
        if focus['row'] in rows:
            lines.append(f"{c} · zéro de remplacement faute de données numériques. Vérifie les sources.")
    for parent,k in f.attrs["links"]:
        g=sheets[parent]
        j=g.index[g[k]==f.at[i,k]][0]
        lines.append(f"Référence via {k} → {ref(parent,g,j)}.")
    for parent,k,target in f.attrs.get("aliases",[]):
        g=sheets[parent]
        j=g.index[g[target]==f.at[i,k]][0]
        lines.append(f"Référence via {k} → {target} · {ref(parent,g,j)}.")
    flagged=0
    for child,k,indices in related:
        g=sheets[child]
        warnings=[j for j in indices if alerts(g,j)]
        flagged+=len(warnings)
        lines.append(f"{child} · {len(indices)} lignes liées via {k}, dont {len(warnings)} avec un signal à vérifier.")
        if indices and (details or not problems):
            candidates=[c for c in g if safe(c) and not identity(c) and
                        all(numeric(g.at[j,c]) or g.at[j,c] is None for j in indices)]
            candidates.sort(key=lambda c:0 if tokens(c) in ("montant","ca","note finale","quantite","cout","consommation","duree") else 1)
            for c in candidates[:2]:
                available=[j for j in indices if numeric(g.at[j,c])]
                if not available:
                    continue
                high=max(available,key=lambda j:g.at[j,c])
                low=min(available,key=lambda j:g.at[j,c])
                avg=mean(g.at[j,c] for j in available)
                lines.append(f"{c} · moyenne {number(avg)} sur {len(available)} valeurs, de {show(g.at[low,c])} (ligne {g.attrs['excel_rows'][low]}) à {show(g.at[high,c])} (ligne {g.attrs['excel_rows'][high]}).")
        if problems and warnings:
            counts={}
            for j in warnings:
                for c in alerts(g,j):
                    label=f"{c} = {show(g.at[j,c])}"
                    counts[label]=counts.get(label,0)+1
            lines.append("Statuts signalés · "+", ".join(f"{k} ({v})" for k,v in counts.items())+".")
        if problems or details:
            subset=warnings if problems else indices
            for j in subset[:10]:
                lines.append(f"{ref(child,g,j)} · {row_summary(g,j)}")
            if len(subset)>10:
                lines.append(f"Extrait de 10 lignes sur {len(subset)}.")
    if problems:
        lines.append("Contrôle les statuts signalés dans les lignes sources. Ils ne suffisent pas à établir une cause." if flagged or alerts(f,i) else
                     "Je n’ai trouvé aucun statut d’alerte reconnu. Des difficultés peuvent exister sans être indiquées dans le classeur.")
    if details and not related:
        lines.append("Aucun lien vers des enregistrements enfants n’a pu être vérifié.")
    opts=["Montre sa fiche" if problems or details else "Quels sont ses points à vérifier et ses difficultés ?","Compare avec les autres"]
    if related:
        opts.append("Ses enregistrements")
    return brief("Fiche" if not (details or problems) else "Enregistrements",lines,opts,focus,"record")


def display_rows(sheets,indices,title,offset=0,query=""):
    page=indices[offset:offset+5]
    lines=[f"{len(indices)} correspondances. Sélectionne une ligne pour ouvrir sa fiche."]
    choices=[]
    for n,i in page:
        f=sheets[n]
        lines.append(ref(n,f,i)+" · "+row_summary(f,i,3))
        choices.append(f"Fiche ligne {f.attrs['excel_rows'][i]} de {n}")
    if len(indices)>offset+5:
        lines.append(f"Extrait des résultats {offset+1} à {offset+5}.")
        if query and len(query)<1900:
            choices.append(f"Page {offset//5+2} · {query}")
    return brief(title,lines,choices)


def lookup(sheets,selected,question,focus_json=None):
    s=norm(question)
    page=re.fullmatch(r"page ([1-9]\d{0,3}) · (.+)",s)
    offset=0
    if page:
        offset=5*(int(page[1])-1)
        s=page[2]
    if WRITE.search(s):
        return brief("Lecture seule",["Aucune donnée modifiée. Utilise la simulation pour examiner l’impact avant validation."])
    if not re.search(r"\b(ses|sa|son|chez)\b|\w+-?\d+",s) and re.search(r"priorite|prioritaire|que devrais.je verifier|ou commencer|que recommandes.tu|principaux probleme|recommandations|que dois.je verifier",s):
        return priorities(sheets)
    if re.fullmatch(r"(?:peux.tu |fais |donne.moi )?(?:analyse|explore|decris|explique|presente|comprends|diagnostic de|quelles sont les entites de) (?:moi |tout )?(?:mon |ce |le |les |du |cet )?(?:classeur|dataset|fichier|tableur|entreprise|jeu de donnees|donnees|business)(?: excel| en detail| en profondeur)?",s) or s in ("quelles sont les entites","quels sont les liens entre les feuilles","de quoi parle ce fichier"):
        return explore(sheets)
    if re.search(r"anomalie|incoherence|qualite des donnees|point[s]? de vigilance|valeurs? aberrantes?",s) and not re.search(r"\b(ses|sa|son|chez)\b|\w+-\d+",s):
        a=diagnostic(sheets)
        notice=warning(question,sheets)
        if notice:
            a["overview"].insert(0,notice+" Voici les contrôles généraux.")
        limits=period_notice(question)
        if limits:
            a["overview"].insert(0,limits)
        return a
    line=re.fullmatch(r"fiche ligne (\d{1,7}) de (.+)",s)
    if line:
        names=[n for n in sheets if norm(n)==line[2]]
        if len(names)==1 and int(line[1]) in sheets[names[0]].attrs['excel_rows']:
            n=names[0]
            return entity(sheets,n,sheets[n].attrs['excel_rows'].index(int(line[1])),"fiche")
        return brief("Ligne introuvable",["Vérifie le nom de la feuille et le numéro de ligne Excel."])
    listing=re.fullmatch(r"(?:montre(?:-moi)?|liste|affiche|donne-moi|quels sont|quelles sont) (?:les |tous les |toutes les )?(.+)",s)
    link=bool(re.search(r"\b(ses|sa|son|elle|lui|il|cette fiche|ce dossier|cet etudiant|ce client|ce produit|ce dernier|celui-ci|celle-ci)\b|compare[- ](?:le|la|avec|par)|^et (?:pour|les|en|sur)",s))
    intent=bool(re.search(r"\b(fiche|qui est|recherche|trouve|profil|dossier|identifiant|consulte|historique|details|parle|propos|dire sur|montre|renseignements|informations|infos|explique|presente|decris|analyse)\b",s))
    idlike=bool(re.search(r"\b[a-z]+[-_]?\d{2,}\b",s))
    if focus_json and s in ("et lui","et elle","et ses notes","ses difficultes","ses enregistrements","montre sa fiche","ses commandes"):
        link=True
    if re.fullmatch(r"[a-z]+[-_]?[0-9]+",s):
        idlike=True
    if not (intent or listing or idlike or (focus_json and link) or s.startswith("cherche ")):
        return None
    if not focus_json and s in ("montre sa fiche","ses enregistrements","compare avec les autres"):
        return brief("Fiche à préciser",["De quelle personne ou de quel dossier s’agit-il ? Indique son identifiant."])
    if not idlike and re.search(r"\b(somme|combien|moyenne|pourcentage|taux|total|mediane|repartition|correlation|top|nombre|ecart)\b",s) and not (focus_json and link):
        return None
    if listing and not link and not idlike and not re.search(r"fiche|dossier|details",s):
        try:
            plan=match(sheets,selected,"combien de "+listing[1])
        except ValueError:
            plan=None
        if isinstance(plan,Plan) and plan.operation=='count' and plan.filters and not plan.group_by:
            n=plan.source_sheet
            f=sheets[n]
            if all(x.column in f and x.comparison=="=" for x in plan.filters):
                rows=[(n,i) for i in f.index if all(f.at[i,x.column]==x.value for x in plan.filters)]
                if rows:
                    return display_rows(sheets,rows,"Enregistrements · "+n,offset,s)
    hits=locate(sheets,s)
    if not hits and idlike and not intent and not focus_json and re.search(r"\b(moyenne|combien|somme|total|taux)\b",s):
        return None
    if focus_json and link and not idlike and re.match(r"^(compare|quell?e?s? sont ses|quell?e? est s[ao]|ses |sa |son |montre sa)",s):
        hits=[]
    if len(hits)>1:
        return display_rows(sheets,hits,"Plusieurs fiches possibles",offset,s)
    if hits:
        return entity(sheets,*hits[0],s)
    if idlike or (intent and not link and re.search(r"fiche|qui est|recherche|profil|identifiant",s)):
        return brief("Recherche",["Aucune fiche certaine. Vérifie l’identifiant complet, le nom ou la référence, y compris les zéros initiaux."],["Analyse ce fichier"])
    if focus_json and link:
        try:
            focus=json.loads(focus_json)
            n=focus["sheet"]
            i=sheets[n].attrs["excel_rows"].index(focus["row"])
        except (ValueError,TypeError,KeyError):
            return brief("Contexte expiré",["Indique à nouveau le nom ou l’identifiant de la fiche."])
        return entity(sheets,n,i,s)
    return None
