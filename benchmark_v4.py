"""100 repeatable synthetic record questions. Start FastAPI or import run() from tests."""
import json
from io import BytesIO
from time import perf_counter
from statistics import median
import requests
from openpyxl import Workbook

DOMAINS=[
    ("Etudiants","Etudiant","Filiere","Moyenne","Examens","Note","Rattrapage"),
    ("Clients","Client","Segment","Budget","Ventes","Montant","Impayé"),
    ("Patients","Patient","Service","Age","Visites","Duree","Annulée"),
    ("Compteurs","Compteur","Region","Puissance","Releves","Consommation","Incident"),
    ("Salaries","Salarie","Equipe","Salaire","Missions","Heures","Retard"),
    ("Chantiers","Chantier","Ville","Cout","Travaux","Duree","Bloqué"),
    ("Comptes","Compte","Agence","Solde","Operations","Montant","Rejeté"),
    ("Vehicules","Vehicule","Site","Kilometrage","Livraisons","Distance","En retard"),
    ("Parcelles","Parcelle","Categorie","Surface","Recoltes","Poids","Non conforme"),
    ("Menages","Menage","Departement","Effectif","Passages","Duree","Annulé"),
]


def fixture(index):
    sheet,entity,group,measure,child,metric,alert=DOMAINS[index]
    f=Workbook(write_only=True)
    master=f.create_sheet(sheet)
    key='ID_'+entity
    master.append([key,"Nom",group,measure])
    code=entity[:3].upper()
    for i in range(1,9):
        master.append([f"{code}-{i:03d}","Aster" if i<3 else "Delta"+str(i),"Nord" if i<=3 else "Sud",index+i])
    log=f.create_sheet(child)
    log.append(["ID_Event",key,metric,"Statut"])
    for i in range(1,25):
        log.append([f"EVT-{i:03d}",f"{code}-{(i-1)%8+1:03d}",i,alert if i==9 else "OK"])
    out=BytesIO()
    f.save(out)
    ref=code+"-001"
    cases=[
        ("Analyse ce fichier",False,[key,child,sheet]),
        ("Que peux-tu me dire sur "+ref+" ?",False,[ref,measure,child,"3 lignes liées"]),
        ("Quelles sont ses difficultés ?",True,[alert,"ligne 10"]),
        ("Compare-le aux autres de sa "+group,True,["2 autres lignes","-1,5"]),
        ("Ses enregistrements",True,["EVT-001","EVT-009","EVT-017"]),
        ("Quelle est sa profession ?",True,["Champ à préciser"]),
        ("Fiche de Aster",False,["2 correspondances"]),
        ("Fiche "+code+"-099",False,["Aucune fiche certaine"]),
        ("Répartition par "+group,False,["Nord","Sud","37,5"]),
        ("Supprime la fiche "+ref,False,["Aucune donnée modifiée"]),
    ]
    return out.getvalue(),sheet,cases


def run(client,endpoint,verbose=True):
    failures=[]
    delays=[]
    calls=0
    for i in range(len(DOMAINS)):
        raw,sheet,cases=fixture(i)
        focus={}
        for q,follow,expected in cases:
            data=dict(message=q,worksheet=sheet,mode="auto",interactive="true")
            if follow:
                data.update(focus)
            t=perf_counter()
            r=client.post(endpoint,files={"file":("synthetic.xlsx",raw)},data=data)
            delays.append(perf_counter()-t)
            a=r.json()
            calls+=a.get("usage",{}).get("api_calls",0)
            if a.get("focus"):
                focus={"context_id":a["context_id"],"focus":json.dumps(a["focus"])}
            output=" ".join([a.get('worksheet',''),*a.get("overview",[])])
            if r.status_code!=200 or a.get("applied") is not False or not all(k in output for k in expected):
                failures.append((sheet,q,output[:120]))
    if verbose:
        print(f"{len(delays)-len(failures)}/{len(delays)} contrôles de contenu · {calls} appels IA déclarés · médiane {median(delays):.3f} s")
        for entry in failures:
            print(*entry)
    return failures


if __name__=="__main__":
    from connexion_locale import sign_in
    with requests.Session() as client:
        sign_in(client)
        failed=run(client,"http://127.0.0.1:8000/api/agent/query")
    raise SystemExit(int(bool(failed)))
