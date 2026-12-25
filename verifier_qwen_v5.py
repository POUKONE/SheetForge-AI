"""Diagnostic local de bout en bout. Données synthétiques uniquement."""
from io import BytesIO
from time import perf_counter
from uuid import uuid4
import json
import requests
from openpyxl import Workbook
from connexion_locale import sign_in


def sample():
    book=Workbook()
    sheet=book.active
    sheet.title="Sites"
    sheet.append(["Code_Site","Region"])
    sheet.append(["A01","Nord"])
    sheet.append(["B02","Sud"])
    sheet=book.create_sheet("Releves")
    sheet.append(["Site_ID","Date","Energie","Temperature","Alerte"])
    for i,(site,period,value) in enumerate([("A01","2026-01",50),("B02","2026-01",30),
                                              ("A01","2026-02",20),("B02","2026-02",10)],2):
        sheet.append([site,period,value,value/2,f'=IF(C{i}>30,"haut","bas")'])
    book.properties.identifier=str(uuid4())
    stream=BytesIO()
    book.save(stream)
    return stream.getvalue()


def run(client,endpoint):
    raw=sample()
    def call(path,**fields):
        start=perf_counter()
        response=client.post(endpoint+"/"+path,files={"file":("controle.xlsx",raw)},data=fields,timeout=360)
        if response.status_code!=200:
            raise RuntimeError(f"HTTP {response.status_code} · {response.text[:220]}")
        answer=response.json()
        print(path,round(perf_counter()-start,2),"s",answer.get("usage"))
        return answer
    profile=call("discover",use_ai="true")
    if "context" not in profile:
        raise RuntimeError("Profil V5.3 absent. Redémarre FastAPI après la mise à jour.")
    context=profile["context"]
    print("Finalité proposée par Qwen",context.get("model_title") or "À confirmer")
    print("Indices vérifiés",context["basis"])
    unit=profile["tables"]["Releves"]["unit"]
    print("Granularité observée",unit["description"])
    for n,t in profile["tables"].items():
        print(n,t["reading"] or "Interprétation indisponible")
    print(profile["links"],profile.get("warning") or "")
    q=call("query",message="Pourquoi cette baisse d'énergie par région ?",discovery_mode="hybrid",interactive="true")
    print(*q["overview"],sep="\n")
    study=q.get("study",{})
    if "diagnostic" not in q:
        print("Diagnostic V5.1 absent. Vérifie le redémarrage du serveur et les fichiers installés.")
    for i,trial in enumerate(q.get("diagnostic",{}).get("attempts",[]),1):
        print(f"Proposition {i}",json.dumps(trial["proposal"],ensure_ascii=False))
        print("Champs différents",trial["differences"] or "aucun")
    print("Étapes",q.get("diagnostic",{}).get("calls",[]))
    print("Plan exécuté",json.dumps(study.get("plan"),ensure_ascii=False))
    print("Origine",study.get("origin"),"·",q.get("diagnostic",{}).get("interpretation"))
    checks={
        "Finalité globale sur ce classeur":bool(context.get("model_title") and
             "nerg" in context["model_title"].casefold() and "site" in context["model_title"].casefold()),
        "Un relevé par site et par mois":unit["fields"]==["Site_ID","Date"] and
            unit["unique"] and unit["distinct"]==4 and unit["precision"]=="mois",
        "Identifiants et références":profile["tables"]["Sites"]["unit"]["keys"]==["Code_Site"]
            and unit["references"]==["Site_ID"] and not unit["keys"],
        "Profil Qwen":all(t["reading"] for t in profile["tables"].values()),
        "Lien vérifié":any(x["status"]=="verified" for x in profile["links"]),
        "Plan Qwen concordant":study.get("origin")=="Qwen + validation Python",
        "Calcul de contrôle":any("Nord · -30 (60 %" in s for s in q["overview"]),
        "Interprétation validée":bool(study.get("interpreted"))
    }
    for k,v in checks.items():
        print("OK" if v else "À revoir",k)
    return all(checks.values())


if __name__=="__main__":
    try:
        with requests.Session() as session:
            session.trust_env=False
            sign_in(session)
            ok=run(session,"http://127.0.0.1:8000/api/agent")
        raise SystemExit(0 if ok else 1)
    except (requests.RequestException,RuntimeError,ValueError,KeyError) as err:
        raise SystemExit("Vérifie FastAPI, les fichiers de la V5 et Ollama. "+str(err)) from err
