"""Which model reads the questions: local Qwen by default, or Gemini when SHEETFORGE_AI=gemini.

post() has the signature of requests.post and answers like Ollama, so the callers and
their checks do not change. Gemini calls are counted per account and per day.
"""
from contextvars import ContextVar
import json
import logging
import os
import re
from time import sleep
from types import SimpleNamespace

import requests

from ..services.owners import all_calls_today, calls_today, give_back, take_call

GEMINI_URL="https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"
GEMINI_MODEL="gemini-3.5-flash-lite"
DAILY_LIMIT=50
TOTAL_LIMIT=200
UNAVAILABLE="L’assistant IA est indisponible pour le moment. Les calculs directs restent disponibles."
log=logging.getLogger("uvicorn.error")
# Set for each request by auth.remember_account.
account=ContextVar("sheetforge_account",default=None)


class AIRefusal(requests.RequestException):
    """The hosted model was not used. The message is written for the user."""

    def __init__(self,code,message):
        super().__init__(message)
        self.code=code


def misconfigured(detail):
    """The user cannot fix the server: the detail goes to its log."""
    log.warning("IA indisponible. %s",detail)
    return AIRefusal("config",UNAVAILABLE)


# --- Settings ---

def choice():
    value=os.environ.get("SHEETFORGE_AI","").strip().lower() or "qwen"
    if value not in ("qwen","gemini"):
        # A typing error must not silently change where the data goes.
        raise misconfigured("Réglage SHEETFORGE_AI inconnu. Valeurs possibles : qwen ou gemini.")
    return value


def hosted():
    return choice()=="gemini"


def ai_name():
    return "Gemini" if hosted() else "Qwen"


def model_name(local):
    if not hosted():
        return local
    return os.environ.get("GEMINI_MODEL","").strip() or GEMINI_MODEL


def setting(name,default):
    try:
        return max(0,int(os.environ.get(name,"")))
    except ValueError:
        return default


def daily_limit():
    """Calls per account and per day."""
    return setting("SHEETFORGE_AI_DAILY_LIMIT",DAILY_LIMIT)


def total_limit():
    """Calls per day for all accounts together. It bounds the bill whatever the number of accounts."""
    return setting("SHEETFORGE_AI_TOTAL_LIMIT",TOTAL_LIMIT)


def gemini_key():
    key=os.environ.get("GEMINI_API_KEY","").strip()
    if not key or not re.fullmatch(r"gemini-[\w.-]+",model_name("")):
        raise misconfigured("Gemini n’est pas configuré. Vérifie GEMINI_API_KEY et GEMINI_MODEL.")
    return key


def status(user_id,local):
    """What the interface shows: where questions go, and what is left today."""
    if not hosted():
        return dict(name="Qwen",model=local,hosted=False,limit=None,used=None,full=False)
    return dict(name="Gemini",model=model_name(local),hosted=True,limit=daily_limit(),used=calls_today(user_id),
                full=all_calls_today()>=total_limit())


# --- Schemas: hosted APIs need closed objects with every property required ---

LIMITS=("maxLength","minLength","maxItems","minItems","minimum","maximum")


def is_map(s):
    return s.get("type")=="object" and isinstance(s.get("additionalProperties"),dict)


def nullable(s):
    return s.get("type")=="null" or any(nullable(x) for x in s.get("anyOf",[]))


def strict(s):
    """Same meaning, in the subset shared by hosted providers."""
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


# --- Gemini ---

def gemini_body(ollama,room,level="MINIMAL"):
    """Translate an Ollama payload. room is the output budget."""
    messages=ollama["messages"]
    # Thinking cannot be switched off and counts as output, so it gets extra room.
    config=dict(responseMimeType="application/json",responseJsonSchema=strict(ollama["format"]),
                maxOutputTokens=room+700,thinkingConfig={"thinkingLevel":level})
    turns=[dict(role="model" if m["role"]=="assistant" else "user",parts=[{"text":m["content"]}]) for m in messages[1:]]
    return dict(systemInstruction={"parts":[{"text":messages[0]["content"]}]},contents=turns,generationConfig=config)


def gemini_read(data):
    """Text, input tokens, output tokens, truncated."""
    u=data.get("usageMetadata") or {}
    answer=(data.get("candidates") or [{}])[0]
    text="".join(b.get("text","") for b in (answer.get("content") or {}).get("parts",[]) if not b.get("thought"))
    return (text,u.get("promptTokenCount",0),u.get("candidatesTokenCount",0)+u.get("thoughtsTokenCount",0),
            answer.get("finishReason")=="MAX_TOKENS")


def seconds_asked(r):
    found=re.search(r'"retryDelay":\s*"([\d.]+)s"',r.text)
    return float(found[1]) if found else 1


def ask_gemini(payload,timeout):
    key=gemini_key()
    user=account.get()
    if user is None:
        raise misconfigured("Compte non identifié. L’appel à Gemini est refusé.")
    limit=daily_limit()
    day=take_call(user,limit,total_limit())
    if not day and calls_today(user)<limit:
        raise AIRefusal("quota","L’IA a atteint sa limite du jour pour l’ensemble des utilisateurs. Les calculs directs restent disponibles. Réessaie demain.")
    if not day:
        raise AIRefusal("quota",f"Tu as utilisé tes {limit} appels IA du jour. Les calculs directs restent disponibles. Réessaie demain.")
    # Reading a whole workbook takes longer than a question.
    patience=90 if sum(len(m["content"]) for m in payload["messages"])>50000 else 40
    connect,read=timeout if isinstance(timeout,tuple) else (3,timeout)
    for attempt in range(2):
        r=requests.post(GEMINI_URL.format(model_name("")),headers={"x-goog-api-key":key},
                        json=gemini_body(payload,payload["options"]["num_predict"]+300,payload["options"].get("thinking","MINIMAL")),
                        timeout=(connect,min(patience,read)),allow_redirects=False)
        if r.status_code not in (429,500,502,503,504) or attempt or (wait:=seconds_asked(r))>5 or "PerDay" in r.text:
            break
        sleep(wait)
    if r.status_code!=200:
        # A refused call costs the account nothing.
        give_back(user,day)
        if r.status_code==429:
            raise AIRefusal("rate","Gemini reçoit trop de demandes pour le moment. Réessaie dans une minute.")
        if r.status_code in (400,401,403,404):
            raise misconfigured(f"Gemini a refusé la demande (HTTP {r.status_code}). Vérifie la clé et le modèle.")
        log.warning("Gemini a répondu HTTP %d.",r.status_code)
        raise AIRefusal("http_error","Gemini est indisponible pour le moment. Réessaie dans un instant.")
    text,sent,received,cut=gemini_read(r.json())
    try:
        text=json.dumps(restore(json.loads(text),payload["format"],payload["format"]),ensure_ascii=False)
    except (ValueError,TypeError,KeyError,AttributeError):
        pass  # The caller rejects an invalid answer, as it does for Qwen.
    data=dict(message={"content":text},prompt_eval_count=sent,eval_count=received,done_reason="length" if cut else "stop")
    return SimpleNamespace(status_code=200,json=lambda:data,raise_for_status=lambda:None)
