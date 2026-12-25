"""Run from SheetForge-AI root with Uvicorn and Ollama running."""
import io
import statistics
import time
from openpyxl import Workbook
import requests
from connexion_locale import sign_in

URL="http://127.0.0.1:8000/api/agent/query"
CASES=[
    ("Somme de CA par Ville", {"sum":{"Paris":130,"Lyon":90}}),
    ("Quel montant de CA avons-nous réalisé à Lyon ?", {"sum":{None:90}}),
    ("Combien de clients distincts avons-nous à Paris ?", {"distinct":{None:2}}),
    ("Donne-moi la moyenne du CA des ventes à Paris", {"avg":{None:65}}),
    ("Ventile par ville le CA total puis le CA moyen",
     {"sum":{"Paris":130,"Lyon":90},"avg":{"Paris":65,"Lyon":90}}),
    ("Combien de ventes ont un CA supérieur à 60 ?", {"count":{None:2}}),
]


def book():
    f=Workbook()
    f.active.title="Ventes"
    for r in [["ID_Client","CA","Ville"],["C1",50,"Paris"],["C1",90,"Lyon"],["C2",80,"Paris"]]:
        f.active.append(r)
    b=io.BytesIO()
    f.save(b)
    return b.getvalue()


def correct(answer,expected):
    parts=[answer,*answer.get("additional",[])]
    if len(parts)!=len(expected):
        return False
    mapped={}
    for a in parts:
        op=a.get("plan",{}).get("operation")
        if op not in expected or op in mapped or a.get("worksheet")!="Ventes":
            return False
        if op=="distinct" and a["plan"].get("column")!="ID_Client":
            return False
        if op in ("sum","avg") and a["plan"].get("column")!="CA":
            return False
        mapped[op]={r["group"]:r["result"] for r in a.get("rows",[])}
    return mapped==expected


def main():
    raw=book()
    session=sign_in(requests.Session())
    for mode in ("qwen","auto"):
        delays=[]
        score=calls=0
        unknown_calls=0
        elapsed=[]
        print("\nMode",mode)
        for q,expected in CASES:
            t=time.perf_counter()
            try:
                r=session.post(URL, files={"file":("demo.xlsx",raw)},
                    data={"worksheet":"Ventes","message":q,"mode":mode},timeout=270)
                a=r.json()
            except (requests.RequestException,ValueError) as e:
                raise SystemExit("Vérifie Uvicorn et Ollama. "+str(e))
            dt=time.perf_counter()-t
            u=a.get("usage",{})
            elapsed.append(dt)
            if not r.ok and "X-SheetForge-Calls" in r.headers:
                u={"api_calls":int(r.headers["X-SheetForge-Calls"]),
                   "model":r.headers.get("X-SheetForge-Model","Qwen"),
                   "total_tokens":r.headers.get("X-SheetForge-Tokens","?")}
            if "api_calls" in u:
                calls+=u["api_calls"]
            else:
                unknown_calls+=1
            if r.status_code==503:
                raise SystemExit(str(a.get("detail","Ollama indisponible"))+f" · {calls} tentative(s) mesurée(s)")
            if r.ok and mode=="qwen" and (not u.get('model','').lower().startswith('qwen') or not u.get('duration_ms')):
                raise SystemExit("Mode Qwen V3 non détecté. Vérifie les fichiers et redémarre FastAPI.")
            good=r.ok and correct(a,expected)
            score+=int(good)
            if r.ok:
                delays.append(dt)
            print("OK" if good else "À revoir",q,round(dt,2),"s",u.get("model","local" if r.ok else "inconnu"),u.get("api_calls","?"),"appels",u.get("total_tokens","?"),"tokens",flush=True)
            if not good:
                print(str(a.get("detail",a.get("rows",a.get("overview"))))[:350])
        print(f"{score}/{len(CASES)} réponses numériques exactes. {calls} appels IA déclarés, erreurs incluses. {unknown_calls} requête(s) sans compteur.")
        print("Durée médiane toutes requêtes",round(statistics.median(elapsed),2),"s")
        if delays:
            print("Durée médiane des réponses HTTP 200",round(statistics.median(delays),2),"s")


if __name__=="__main__":
    main()
