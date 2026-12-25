"""Compare hosted models on SheetForge's own prompts. Run from the SheetForge-AI root.

    python comparer_api.py --a-blanc     no network, checks the script itself
    python comparer_api.py               every provider that has a key in .env

Keys: GEMINI_API_KEY (free tier), MISTRAL_API_KEY, OPENAI_API_KEY, ANTHROPIC_API_KEY.
Only the synthetic demo workbook is sent. The application is not modified: inside this
process, calls meant for Ollama are redirected to the provider being measured.
"""
import argparse
import json
import math
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import median
from time import perf_counter, sleep
from types import SimpleNamespace

import requests
from dotenv import load_dotenv

ROOT=Path(__file__).resolve().parent
DEMO=ROOT/"frontend/public/demo/SheetForge_Demo_V6.xlsx"
REPORT=ROOT/"temp/comparaison_api.json"

# Dollars per million tokens (input, output), official price lists read on 2026-12-25.
# Gemini: the paid rate, shown for comparison. The free tier limits calls per minute, hence the pause.
PROVIDERS={
    "gemini":dict(label="Gemini 3.5 Flash-Lite",key="GEMINI_API_KEY",model="gemini-3.5-flash-lite",pause=6.5,
                  url="https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent",
                  price=(.30,2.50)),
    "mistral":dict(label="Mistral Small 4 (UE)",key="MISTRAL_API_KEY",model="mistral-small-2603",
                   url="https://api.eu.mistral.ai/v1/chat/completions",price=(.165,.66)),
    "openai":dict(label="GPT-6 Luna",key="OPENAI_API_KEY",model="gpt-6-luna",
                  url="https://api.openai.com/v1/chat/completions",price=(.10,.50)),
    "anthropic":dict(label="Claude Haiku 5.5",key="ANTHROPIC_API_KEY",model="claude-haiku-5-5",
                     url="https://api.anthropic.com/v1/messages",price=(.10,.50)),
}


# --- Schemas: hosted APIs need closed objects with every property required ---

LIMITS=("maxLength","minLength","maxItems","minItems","minimum","maximum")


def is_map(s):
    return s.get("type")=="object" and isinstance(s.get("additionalProperties"),dict)


def nullable(s):
    return s.get("type")=="null" or any(nullable(x) for x in s.get("anyOf",[]))


def strict(s):
    """Same meaning, in the subset shared by all providers."""
    out={k:s[k] for k in ("type","enum","const","$ref") if k in s}
    if is_map(s):
        pair={"key":{"type":"string"},"value":strict(s["additionalProperties"])}
        out=dict(type="array",items=dict(type="object",properties=pair,required=["key","value"],additionalProperties=False))
    elif s.get("type")=="object":
        needed=s.get("required",[])
        out["properties"]={}
        for name,p in s.get("properties",{}).items():
            q=strict(p)
            out["properties"][name]=q if name in needed or nullable(p) else {"anyOf":[q,{"type":"null"}]}
        out.update(required=list(out["properties"]),additionalProperties=False)
    if "items" in s:
        out["items"]=strict(s["items"])
    if "anyOf" in s:
        out["anyOf"]=[strict(x) for x in s["anyOf"]]
    if "$defs" in s:
        out["$defs"]={k:strict(v) for k,v in s["$defs"].items()}
    limits=[f"{k}={s[k]}" for k in LIMITS if k in s]
    if limits and "$ref" not in out:
        out["description"]=", ".join(limits)
    return out


def restore(value,s,root):
    """Back to the shape the application validates."""
    if "$ref" in s:
        s=root["$defs"][s["$ref"].split("/")[-1]]
    if is_map(s) and isinstance(value,list):
        return {x["key"]:x["value"] for x in value}
    if s.get("type")=="object" and isinstance(value,dict):
        props=s.get("properties",{})
        return {k:restore(v,props.get(k,{}),root) for k,v in value.items()
                if v is not None or k not in props or nullable(props[k])}
    if s.get("type")=="array" and isinstance(value,list):
        return [restore(v,s.get("items",{}),root) for v in value]
    return value


# --- Providers ---

def build(name,ollama,reasoning):
    """HTTP headers and body for one Ollama payload."""
    p=PROVIDERS[name]
    key=os.environ.get(p["key"],"")
    schema=strict(ollama["format"])
    # Tokenizers differ, so the application's limit gets the same margin everywhere.
    room=ollama["options"]["num_predict"]+(4000 if reasoning else 300)
    messages=ollama["messages"]
    if name=="gemini":
        # Thinking cannot be switched off and counts as output, so it gets extra room.
        config=dict(responseMimeType="application/json",responseJsonSchema=schema,maxOutputTokens=room+700,
                    thinkingConfig={"thinkingLevel":"LOW" if reasoning else "MINIMAL"})
        turns=[dict(role="model" if m["role"]=="assistant" else "user",parts=[{"text":m["content"]}]) for m in messages[1:]]
        return {"x-goog-api-key":key},dict(systemInstruction={"parts":[{"text":messages[0]["content"]}]},
                                           contents=turns,generationConfig=config)
    if name=="anthropic":
        body=dict(model=p["model"],max_tokens=room,system=messages[0]["content"],messages=messages[1:],
                  thinking={"type":"adaptive"} if reasoning else {"type":"disabled"},
                  output_config={"format":{"type":"json_schema","schema":schema}})
        if reasoning:
            body["output_config"]["effort"]="low"
        return {"Authorization":"Bearer "+key,"anthropic-version":"2026-10-21"},body
    body=dict(model=p["model"],messages=messages,response_format={"type":"json_schema",
              "json_schema":{"name":"reponse","strict":True,"schema":schema}})
    if name=="openai":
        body.update(max_completion_tokens=room,reasoning_effort="low" if reasoning else "none",store=False)
    else:
        body.update(max_tokens=room,reasoning_effort="high" if reasoning else "none",temperature=0)
    return {"Authorization":"Bearer "+key},body


def read(name,data):
    """Text, input tokens, output tokens, truncated."""
    if name=="gemini":
        u=data["usageMetadata"]
        answer=(data.get("candidates") or [{}])[0]
        text="".join(b.get("text","") for b in answer.get("content",{}).get("parts",[]) if not b.get("thought"))
        return (text,u.get("promptTokenCount",0),u.get("candidatesTokenCount",0)+u.get("thoughtsTokenCount",0),
                answer.get("finishReason")=="MAX_TOKENS")
    u=data["usage"]
    if name=="anthropic":
        text="".join(b["text"] for b in data["content"] if b["type"]=="text")
        sent=u["input_tokens"]+(u.get("cache_read_input_tokens") or 0)+(u.get("cache_creation_input_tokens") or 0)
        return text,sent,u["output_tokens"],data["stop_reason"]=="max_tokens"
    choice=data["choices"][0]
    text=choice["message"].get("content") or ""
    if isinstance(text,list):
        text="".join(b.get("text","") for b in text if b.get("type")=="text")
    return text,u["prompt_tokens"],u["completion_tokens"],choice["finish_reason"]=="length"


class Stop(BaseException):
    """Leaves the application's own error handling alone."""


class Gateway:
    """Stands in for the requests module inside the two files that call Ollama."""
    RequestException=requests.RequestException
    Timeout=requests.Timeout
    ConnectionError=requests.ConnectionError

    def __init__(self,name,args):
        self.name,self.args=name,args
        self.calls=[]
        self.cost=0
        self.oracle=None
        self.last=-math.inf
        self.gap=PROVIDERS[name].get("pause",0) if args.pause is None else args.pause

    def wait(self):
        """Keep calls apart. Not counted in the measured delays."""
        sleep(max(0,self.last+self.gap-perf_counter()))
        self.last=perf_counter()

    def post(self,_url,json=None,timeout=None,**_):
        call=dict(status="erreur",raw=None)
        self.calls.append(call)
        if self.args.a_blanc:
            build(self.name,json,self.args.raisonnement)
            answer=self.oracle(json)
            back=restore(expand(answer,json["format"],json["format"]),json["format"],json["format"])
            call.update(status="ok",raw=back,seconds=0,sent=0,received=0)
            return self.reply(back,0,0,"stop")
        if self.cost>=self.args.budget:
            raise Stop(f"budget de {self.args.budget} $ atteint")
        headers,body=build(self.name,json,self.args.raisonnement)
        for attempt in range(3):
            self.wait()
            started=perf_counter()
            try:
                r=requests.post(PROVIDERS[self.name]["url"],headers=headers,json=body,timeout=timeout,allow_redirects=False)
            except requests.RequestException as exc:
                call["status"]=type(exc).__name__
                raise
            call["seconds"]=perf_counter()-started
            if r.status_code not in (429,500,502,503,529) or attempt==2 or "PerDay" in r.text:
                break
            call["retries"]=attempt+1
            asked=re.search(r'"retryDelay":\s*"([\d.]+)s"',r.text)
            sleep(min(65,float(asked[1])+1) if asked else 2+4*attempt)
        if r.status_code!=200:
            detail=r.text[:400].replace(os.environ[PROVIDERS[self.name]["key"]],"***")
            call["status"]=f"HTTP {r.status_code}"
            if "PerDay" in r.text:
                raise Stop("quota gratuit du jour épuisé, relance demain ou avec --repetitions 1")
            # A refused request says nothing about the model: stop instead of scoring it.
            raise Stop(f"HTTP {r.status_code} · {detail}")
        text,sent,received,cut=read(self.name,r.json())
        price=PROVIDERS[self.name]["price"]
        self.cost+=(sent*price[0]+received*price[1])/1e6
        call.update(sent=sent,received=received)
        try:
            raw=restore(loads(text),json["format"],json["format"])
        except (ValueError,TypeError,KeyError):
            call["status"]="tronqué" if cut else "JSON invalide"
            return self.reply(None,sent,received,"length" if cut else "stop",text)
        call.update(status="ok",raw=raw)
        return self.reply(raw,sent,received,"length" if cut else "stop")

    @staticmethod
    def reply(raw,sent,received,reason,text=None):
        content=text if raw is None else dumps(raw)
        data=dict(message={"content":content},prompt_eval_count=sent,eval_count=received,done_reason=reason)
        return SimpleNamespace(status_code=200,json=lambda:data,raise_for_status=lambda:None)


loads=json.loads


def dumps(x):
    return json.dumps(x,ensure_ascii=False)


def expand(value,s,root):
    """Dry run only: what a provider would return for an ideal answer."""
    if "$ref" in s:
        s=root["$defs"][s["$ref"].split("/")[-1]]
    if is_map(s):
        return [{"key":k,"value":v} for k,v in value.items()]
    if s.get("type")=="object":
        return {k:expand(value[k],p,root) if value.get(k) is not None else None for k,p in s["properties"].items()}
    if s.get("type")=="array":
        return [expand(v,s["items"],root) for v in value]
    return value


# --- Questions. Expected figures come from the four demo readings ---

def step(operation,column=None,group_by=None,filters=(),**more):
    return dict(source_sheet="Releves",operation=operation,column=column,group_by=group_by,
                filters=[dict(column=c,comparison=o,value=v) for c,o,v in filters],**more)


# question, expected {operation: {group: value}}, ideal plan. None means the model must ask for clarification.
PLANS=[
    ("Quelle quantité totale d’énergie a-t-on relevée ?",{"sum":{None:110}},[step("sum","Energie")]),
    ("Donne-moi la température moyenne de tous les relevés",{"avg":{None:18.25}},[step("avg","Temperature")]),
    ("Combien de relevés dépassent 25 d’énergie ?",{"count":{None:2}},[step("count",filters=[("Energie",">",25)])]),
    ("Quelle est l’énergie totale par site ?",{"sum":{"A01":70,"B02":40}},[step("sum","Energie","Site_ID")]),
    ("Quelle est l’énergie totale du site B02 ?",{"sum":{None:40}},[step("sum","Energie",filters=[("Site_ID","=","B02")])]),
    ("Combien de sites différents apparaissent dans les relevés ?",{"distinct":{None:2}},[step("distinct","Site_ID")]),
    ("Quelle est la température la plus basse observée ?",{"min":{None:15}},[step("min","Temperature")]),
    ("Donne la somme puis la moyenne de l’énergie",{"sum":{None:110},"avg":{None:27.5}},
     [step("sum","Energie"),step("avg","Energie")]),
    ("Quelle est la pression moyenne des relevés ?",None,[step("clarify")]),
    ("Quelle sera l’énergie consommée en mars 2026 ?",None,[step("clarify")]),
]

# question, ideal study
STUDIES=[
    ("Pourquoi l’énergie baisse-t-elle entre janvier et février par région ?",
     dict(operation="contributions",sheet="Releves",measure="Energie",group="Region",time="Date",aggregate="sum",other="")),
    ("Compare l’énergie moyenne par site",
     dict(operation="compare",sheet="Releves",measure="Energie",group="Site_ID",time="",aggregate="mean",other="")),
    ("Quelle est l’évolution mensuelle de la température moyenne ?",
     dict(operation="trend",sheet="Releves",measure="Temperature",group="",time="Date",aggregate="mean",other="")),
    ("Y a-t-il une corrélation entre Energie et Temperature ?",
     dict(operation="correlation",sheet="Releves",measure="Energie",group="",time="",aggregate="sum",other="Temperature")),
]

CHAT=[("Quelle est la somme de l’énergie pour le Nord en janvier 2026 ?",50),("Et pour le Sud ?",30),
      ("Compare avec février",10),("Explique ce résultat",10)]

READING=dict(purpose="Suivi mensuel de l’énergie et de la température par site",sheets=[
    dict(sheet="Sites",domain="Énergie",entity="Site",grain="Un site par ligne",identifiers=["Code_Site"],
         dimensions=["Region"],indicators=[],relations=[],rules=[]),
    dict(sheet="Releves",domain="Énergie",entity="Relevé",grain="Un relevé mensuel par site",identifiers=["Site_ID"],
         dimensions=["Date"],indicators=["Energie","Temperature"],relations=[],rules=[])])


def close(a,b):
    return type(a) in (int,float) and math.isclose(a,b,abs_tol=.005)


def matches(answer,expected):
    parts=[answer,*answer.get("additional",[])]
    found={p["plan"]["operation"]:{r["group"]:r["result"] for r in p["rows"]} for p in parts}
    return len(parts)==len(expected) and found.keys()==expected.keys() and all(
        found[op].keys()==groups.keys() and all(close(found[op][g],v) for g,v in groups.items())
        for op,groups in expected.items())


def measure(name,args):
    """One provider, in its own process."""
    sys.stdout.reconfigure(encoding="utf8")
    load_dotenv(ROOT/".env")
    # The application only accepts a local Qwen name. No Ollama call leaves this script.
    os.environ.update(OLLAMA_BASE_URL="http://127.0.0.1:11434",OLLAMA_MODEL="qwen2.5:7b")
    from fastapi import HTTPException
    from fastapi.testclient import TestClient
    from backend.app.agents import context_model,qwen_analysis
    from backend.app.api.auth import current_user
    from backend.app.api.questions import catalog
    from backend.app.main import app
    from backend.app.services import discovery

    gate=Gateway(name,args)
    context_model.requests=qwen_analysis.requests=gate
    app.dependency_overrides[current_user]=lambda:{"id":"comparaison","email":"comparaison"}
    client=TestClient(app)
    raw=DEMO.read_bytes()
    upload=lambda:{"file":("demo.xlsx",raw)}
    report=discovery.discover("demo.xlsx",raw,1,False)
    sheets=discovery.attach(catalog("demo.xlsx",raw,header_row=1),report["links"])
    scores={}
    details=[]
    stopped=None

    def note(kind,question,good,since,info=""):
        s=scores.setdefault(kind,[0,0])
        s[0]+=bool(good)
        s[1]+=1
        used=gate.calls[since:]
        details.append(dict(kind=kind,question=question,ok=bool(good),info=str(info)[:300],
                            calls=len(used),raw=[c["raw"] for c in used]))

    try:
        for _ in range(args.repetitions):
            # 1. Reading the workbook, judged on the raw answer before the application corrects it.
            mark=len(gate.calls)
            gate.oracle=lambda _:READING
            with discovery._lock:
                discovery._cache.clear()
            client.post("/api/agent/discover",files=upload(),data=dict(header_row=1))
            answer=gate.calls[-1]["raw"] if len(gate.calls)>mark else None
            read_sheets={s.get("sheet"):s for s in (answer or {}).get("sheets",[])}
            columns={n:set(t["columns"]) for n,t in report["tables"].items()}
            exact=read_sheets.keys()==columns.keys() and all(
                set(s["identifiers"]+s["dimensions"]+s["indicators"])<=columns[n] for n,s in read_sheets.items())
            good=exact and set(read_sheets["Releves"]["indicators"])=={"Energie","Temperature"} \
                and "Code_Site" in read_sheets["Sites"]["identifiers"]
            note("lecture","Lecture du classeur",good,mark,(answer or {}).get("purpose",""))

            # 2. Calculation plans, checked against known figures.
            for question,expected,ideal in PLANS:
                mark=len(gate.calls)
                gate.oracle=lambda _,ideal=ideal:{"steps":ideal}
                try:
                    result=qwen_analysis.analyze(sheets,None,question)
                    good=expected is not None and matches(result,expected)
                    info=[[p["plan"]["operation"],p["rows"]] for p in [result,*result.get("additional",[])]]
                except (HTTPException,ValueError) as exc:
                    # The application refuses clarify plans, so look at what the model proposed.
                    last=gate.calls[-1]["raw"] or {}
                    good=expected is None and any(s.get("operation")=="clarify" for s in last.get("steps",[]))
                    info=getattr(exc,"detail",exc)
                note("calculs" if expected else "prudence",question,good,mark,info)

            # 3. Analyses, compared with the plan Python derives by itself.
            for question,ideal in STUDIES:
                mark=len(gate.calls)
                gate.oracle=lambda body,ideal=ideal:(ideal if "operation" in body["format"]["properties"]
                                                     else dict(lead=0,evidence=[],check="Les mois sont-ils complets ?"))
                a=client.post("/api/agent/query",files=upload(),data=dict(message=question,mode="auto",
                              discovery_mode="hybrid",interactive="true",header_row=1)).json()
                attempts=a.get("diagnostic",{}).get("attempts",[])
                good=attempts and not attempts[0]["differences"] and a["study"]["interpreted"]
                note("analyses",question,good,mark,attempts[0]["differences"] if attempts else a.get("overview"))

            # 4. The explanation that times out with the local model.
            previous=None
            mark=len(gate.calls)
            gate.oracle=lambda _:dict(lead=0,question=0)
            for question,expected in CHAT:
                data=dict(message=question,conversation="true",interactive="true",mode="auto",
                          discovery_mode="hybrid",header_row=1)
                if previous:
                    data.update(previous_plan=dumps(previous["plan"]),context_id=previous["context_id"])
                    if previous.get("baseline_filter"):
                        data["baseline_filter"]=dumps(previous["baseline_filter"])
                previous=client.post("/api/agent/query",files=upload(),data=data).json()
                if previous["rows"][0]["result"]!=expected:
                    raise RuntimeError("Le calcul local a changé : "+question)
            note("explication",CHAT[-1][0],previous["reading_origin"].startswith("Qwen"),mark,previous.get("ai_notice",""))
    except Stop as exc:
        stopped=str(exc)

    done=[c for c in gate.calls if "received" in c]
    times=sorted(c["seconds"] for c in done)
    return dict(name=name,label=PROVIDERS[name]["label"],model=PROVIDERS[name]["model"],scores=scores,stopped=stopped,
                calls=len(gate.calls),failures=[c["status"] for c in gate.calls if c["status"]!="ok"],
                retries=sum(c.get("retries",0) for c in gate.calls),
                median_s=round(median(times),2) if times else None,
                p90_s=round(times[math.ceil(.9*len(times))-1],2) if times else None,
                sent=sum(c["sent"] for c in done),received=sum(c["received"] for c in done),
                cost=gate.cost,details=details)


def show(results,args):
    kinds=["lecture","calculs","prudence","analyses","explication"]
    print("\nRéponses justes sur nombre de tests · "+str(args.repetitions)+" passage(s)\n")
    print(f'{"":24}'+"".join(f"{k:>13}" for k in kinds)+f'{"médiane":>10}{"9 sur 10 <":>12}{"coût $":>10}{"$/1000 appels":>15}')
    for r in results:
        cells="".join(f'{"/".join(map(str,r["scores"].get(k,["-"]))):>13}' for k in kinds)
        n=r["calls"] or 1
        print(f'{r["label"]:24}{cells}{str(r["median_s"])+" s":>10}{str(r["p90_s"])+" s":>12}{r["cost"]:>10.4f}{1000*r["cost"]/n:>15.3f}')
    if any(r["name"]=="gemini" for r in results):
        print("Gemini : le coût affiché est celui de l’offre payante. Il est de 0 $ avec une clé sans facturation.")
    for r in results:
        if r["stopped"]:
            print(f'\n{r["label"]} · test interrompu, scores incomplets · {r["stopped"]}')
        if r["failures"] or r["retries"]:
            print(f'\n{r["label"]} · appels en échec : {", ".join(r["failures"]) or "aucun"} · nouvelles tentatives : {r["retries"]}')
        missed={(d["kind"],d["question"],d["info"]) for d in r["details"] if not d["ok"]}
        if missed:
            print(f'\n{r["label"]} · à revoir')
            for kind,question,info in sorted(missed):
                print(f" - [{kind}] {question} → {info}")
        titles={d["info"] for d in r["details"] if d["kind"]=="lecture" and d["info"]}
        for t in sorted(titles):
            print(f'{r["label"]} · finalité proposée : {t}')


def main():
    sys.stdout.reconfigure(encoding="utf8")
    parser=argparse.ArgumentParser(description="Compare Gemini, Mistral, GPT-6 Luna et Claude Haiku sur le classeur de démo.")
    parser.add_argument("--a-blanc",action="store_true",help="aucun appel réseau : vérifie seulement le script")
    parser.add_argument("--ia",nargs="+",choices=PROVIDERS,default=list(PROVIDERS),help="IA à tester")
    parser.add_argument("--repetitions",type=int,choices=range(1,11),default=3,metavar="1-10")
    parser.add_argument("--raisonnement",action="store_true",help="active le raisonnement (plus lent et plus cher)")
    parser.add_argument("--budget",type=float,default=.20,help="plafond en dollars par IA (0.20 par défaut)")
    parser.add_argument("--pause",type=float,help="secondes entre deux appels (6.5 par défaut pour Gemini, 0 sinon)")
    args=parser.parse_args()
    load_dotenv(ROOT/".env")
    names=args.ia if args.a_blanc else [n for n in args.ia if os.environ.get(PROVIDERS[n]["key"])]
    for n in args.ia:
        if n not in names:
            print(f'{PROVIDERS[n]["label"]} ignoré : {PROVIDERS[n]["key"]} absent de .env')
    if not names:
        raise SystemExit("Aucune clé trouvée. Ajoute-en une dans .env, ou lance avec --a-blanc.")
    print("Test à blanc, sans réseau" if args.a_blanc else "Envoi du classeur de démo à : "+", ".join(PROVIDERS[n]["label"] for n in names),flush=True)
    with ProcessPoolExecutor(len(names)) as pool:
        results=list(pool.map(measure,names,[args]*len(names)))
    show(results,args)
    if args.a_blanc:
        if any(r["stopped"] or r["failures"] or any(a!=b for a,b in r["scores"].values()) for r in results):
            raise SystemExit("\nLe script ne valide pas ses propres réponses idéales.")
        print("\nOK · le script fonctionne. Ces scores ne disent rien des IA.")
        return
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text(json.dumps(dict(options=vars(args),results=results),ensure_ascii=False,indent=1),encoding="utf8")
    print("\nDétail des réponses :",REPORT.relative_to(ROOT))


if __name__=="__main__":
    main()
