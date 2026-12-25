"""Run from the root of SheetForge with FastAPI running. Uses synthetic data only."""
from io import BytesIO
import json
import sys
from time import perf_counter
import requests
from connexion_locale import sign_in
from demo_v6 import create_demo


def main():
    session=sign_in(requests.Session())
    if "--preparer" in sys.argv:
        from backend.app.agents.qwen_analysis import OLLAMA_MODEL, OLLAMA_BASE_URL, local_config
        local_config()
        print("Préparation locale ·",OLLAMA_MODEL,flush=True)
        started=perf_counter()
        warm=requests.post(OLLAMA_BASE_URL+"/api/chat",allow_redirects=False,timeout=(3,150),
            json={"model":OLLAMA_MODEL,"messages":[{"role":"user","content":"Réponds OK."}],
                  "stream":False,"keep_alive":"10m","options":{"num_ctx":4096,"num_predict":4,"temperature":0}})
        if warm.status_code!=200:
            raise SystemExit(f"Préparation Ollama HTTP {warm.status_code} · {warm.text[:200]}")
        info=warm.json()
        print("Préparation · 1 appel supplémentaire ·",round(perf_counter()-started,2),
              "s · tokens entrée / sortie",info.get("prompt_eval_count"),info.get("eval_count"))
    book=BytesIO()
    create_demo(book)
    previous=None
    for question,expected in [
        ("Quelle est la somme de l’énergie pour le Nord en janvier 2026 ?",50),
        ("Et pour le Sud ?",30),
        ("Compare avec février",10),
        ("Explique ce résultat",10),
    ]:
        fields=dict(message=question,conversation="true",interactive="true",mode="auto",
                    discovery_mode="hybrid",header_row=1)
        if previous:
            fields.update(previous_plan=json.dumps(previous["plan"]),context_id=previous["context_id"])
            if previous.get("baseline_filter"):
                fields["baseline_filter"]=json.dumps(previous["baseline_filter"])
        start=perf_counter()
        response=session.post("http://127.0.0.1:8000/api/agent/query",data=fields,
                               files={"file":("demo.xlsx",book.getvalue())},timeout=150)
        if response.status_code != 200:
            raise SystemExit(f"HTTP {response.status_code} · {response.text[:400]}")
        answer=response.json()
        print(question,round(perf_counter()-start,2),"s",answer.get("usage"))
        if not answer.get("rows") or answer["rows"][0]["result"]!=expected:
            raise SystemExit("Résultat attendu "+str(expected)+" · "+str(answer)[:600])
        print("OK",expected,answer["label"])
        for line in answer.get("commentary",[]):
            print(line)
        if question.startswith("Compare") and not any("-66" in s for s in answer.get("commentary",[])):
            raise SystemExit("Écart attendu de -66,67 % non vérifié.")
        if question.startswith("Explique"):
            lines=" ".join(answer.get("commentary",[]))
            for expected_text in ["Nord passe de 50 à 20","-6,67 points","Nord, -30 (60 %","Temperature passe de 21 à 19"]:
                if expected_text not in lines:
                    raise SystemExit("V6.5 · constat attendu absent · "+expected_text)
            print("OK · comparaison, contribution et mesure complémentaire")
            print("Diagnostic",answer.get("qwen_diagnostic","Serveur V6.5 non détecté"))
            if not any("-66,67" in s for s in answer.get("commentary",[])):
                raise SystemExit("Comparaison perdue. Vérifie le chargement du correctif V6.5.")
        previous=answer
    if not previous.get("reading_origin","").startswith("Qwen") or not previous["usage"]["api_calls"]:
        diagnostic=previous.get("qwen_diagnostic",{})
        print(previous.get("ai_notice","Explication locale."))
        if diagnostic.get("status")=="timeout":
            print("Essaie le préchargement du modèle avec python verifier_qwen_v65.py --preparer")
        if diagnostic.get("http_status")==404:
            print("Compare ollama list au nom de modèle affiché.")
        raise SystemExit("Calculs et comparaison corrects. Qwen non validé.")
    print("OK · 4 résultats vérifiés et lecture Qwen acceptée ·",previous["usage"]["model"])


if __name__=="__main__":
    try:
        main()
    except requests.RequestException as error:
        raise SystemExit("Vérifie FastAPI sur le port 8000. "+str(error))
