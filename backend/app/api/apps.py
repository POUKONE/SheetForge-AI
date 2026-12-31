"""Approved, workbook-derived applications. Store only selected columns."""
from contextlib import contextmanager, closing
from datetime import date, datetime
from hashlib import sha256
from io import BytesIO
import json
import math
import os
from pathlib import Path
import re
import secrets
import sqlite3
from typing import Literal
from zipfile import BadZipFile
from xml.etree.ElementTree import ParseError

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Response, UploadFile
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.utils.exceptions import InvalidFileException
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from .auth import current_user, paced, remember_account
from .simulation import _read_rule, SUPPORTED_OPERATORS
from ..services import business, cloud, limits, owners
from ..services.catalog import catalog
from ..services.dashboard import month_key, summary
from ..services.discovery import discover
from ..services.excel_reader import read_excel_file, MAX_FILE_SIZE, MAX_ROWS
from ..services.names import heading, linked_names, naming, searching
from ..services.records import numeric, personal, safe
from ..services.dialogue import norm

router=APIRouter(prefix="/api/apps",tags=["Applications locales"])


class Strict(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True,allow_inf_nan=False)


class Selection(Strict):
    sheet:str
    title:str=Field(min_length=1,max_length=72)
    fields:list[str]=Field(min_length=1,max_length=64)
    measure:str=""
    group:str=""
    agg:Literal["sum","mean","count"]="count"
    editable:bool=False


Tab=Literal["analytics","records","assistant"]
TABS=["analytics","records","assistant"]


class Blueprint(Strict):
    title:str=Field(min_length=1,max_length=120)
    about:str=Field("",max_length=700)
    modules:list[Selection]=Field(min_length=1,max_length=10)
    tabs:list[Tab]=Field(default_factory=lambda:list(TABS),max_length=3)
    approved:bool


def fail(message,code=422):
    raise HTTPException(code,message)


def clean(v):
    if v is None or isinstance(v,str) and v.startswith("="):
        return None
    if isinstance(v,datetime):
        return v.date().isoformat() if v.time()==datetime.min.time() else v.isoformat()
    if isinstance(v,date):
        return v.isoformat()
    if numeric(v) or type(v) is bool:
        return v
    return str(v)


def rule_for(raw,index):
    rule=None
    for line,v in zip(raw.attrs["excel_rows"],raw.iloc[:,index]):
        try:
            candidate=_read_rule(v,line,index+1,len(raw.columns))
        except ValueError:
            return None
        if rule is not None and candidate!=rule:
            return None
        rule=candidate
    if rule:
        rule["input"]=raw.columns[rule.pop("source_index")-1]
    return rule


def propose(name,content,header,about=None):
    report=discover(name,content,header,False)
    frames=catalog(name,content,header)
    raw=read_excel_file(name,content,header_row=header)
    modules=[]
    for n,t in report["tables"].items():
        f=frames[n]
        fields=[]
        for i,col in enumerate(f):
            if col not in t["columns"] or not safe(col):
                continue
            info=t["columns"][col]
            values=f[col].dropna()
            kind="number" if len(values) and all(numeric(v) for v in values) else "text"
            if info["role"]=="date":
                kind="date"
            if len(values) and all(type(v) is bool for v in values):
                kind="bool"
            formula=any(isinstance(v,str) and v.startswith("=") for v in raw[n][col])
            rule=rule_for(raw[n],i) if formula else None
            if rule and (not safe(rule["input"]) or str(rule["true_value"]).startswith("=") or str(rule["false_value"]).startswith("=")):
                rule=None
            told=about["columns"].get(n,{}).get(col,{}) if about else {}
            fields.append(dict(name=col,meaning=told.get("meaning",""),unit=told.get("unit",""),kind=kind,role=info["role"],distinct=info["distinct"],
                               key=col in t["unit"]["keys"],formula=formula,rule=rule,
                               replacements=f.attrs["fallback"].get(col,0)))
        if not fields:
            continue
        group=next((x["name"] for x in fields if x["role"]=="dimension" and 1<x["distinct"]<=30),"")
        measure=next((x["name"] for x in fields if x["role"]=="mesure" and not x["formula"]),"")
        view=about["sheets"].get(n) if about else None
        extra={}
        if view:
            # The names were checked against the workbook. Formulas stay excluded from the main measure.
            names={x["name"]:x for x in fields}
            if view["measure"] in names and not names[view["measure"]]["formula"]:
                measure=view["measure"]
            if view["group"] in names:
                group=view["group"]
            extra=dict(title=view["title"],role=view["role"],useful=view["useful"],
                       agg=(view["aggregate"] if view["aggregate"]!="count" else "mean") if measure and view["measure"]==measure else "count")
        modules.append(dict(**extra,sheet=n,rows=len(f),grain=t["unit"]["description"],fields=fields,
                            group=group,measure=measure,unresolved=t["unresolved"]))
    if not modules:
        fail("Aucune colonne disponible pour cette application.")
    context=report["context"]
    modules.sort(key=lambda m:(not m.get("useful",True),m["sheet"]!=context["focus"]))
    if about and not any(m.get("useful") for m in modules):
        modules[0]["useful"]=True
    links=[]
    for e in report["links"]:
        if e["status"]=="verified":
            parent=next((m for m in modules if m["sheet"]==e["parent"]),None)
            links.append({**e,"name":naming(e["parent"],parent["fields"],e["target"]) if parent else None})
    title=(about["title"] if about else "") or context["model_title"] or (context["title"] if context["focus"] else Path(name).stem)
    return dict(title=title[:120],about=about["description"] if about else "",modules=modules,links=links),frames


def compile_app(plan,proposal):
    if not plan.approved:
        fail("Confirme la sélection avant la création.",409)
    if not plan.title.strip() or len({m.sheet for m in plan.modules})!=len(plan.modules):
        fail("Vérifie le titre et la sélection de feuilles.")
    modules=[]
    for s in plan.modules:
        source=next((x for x in proposal["modules"] if x["sheet"]==s.sheet),None)
        if not source or not s.title.strip() or len(set(s.fields))!=len(s.fields):
            fail("Feuille ou sélection de champs invalide.")
        available={x["name"]:x for x in source["fields"]}
        if not set(s.fields)<=set(available):
            fail("Un champ sélectionné est indisponible.")
        if s.group and s.group not in s.fields:
            fail("La catégorie du graphique doit être incluse.")
        if s.agg!="count" and (s.measure not in s.fields or available[s.measure]["role"]!="mesure"):
            fail("Choisis un indicateur numérique inclus dans le module.")
        fields=[]
        for c in s.fields:
            field=available[c].copy()
            rule=field["rule"]
            if rule and (rule["input"] not in s.fields or available[rule["input"]]["formula"]
                         or available[rule["input"]]["kind"]!="number"):
                field["rule"]=None
            if s.editable and field["formula"] and not field["rule"]:
                fail(f"{s.sheet} · {c} est un calcul figé. Retire ce champ ou passe en lecture seule.")
            fields.append(field)
        modules.append({**s.model_dump(),"fields":fields,"grain":source["grain"]})
    links=[]
    for e in proposal["links"]:
        child=next((i for i,m in enumerate(plan.modules) if m.sheet==e["sheet"] and e["key"] in m.fields),None)
        parent=next((i for i,m in enumerate(plan.modules) if m.sheet==e["parent"] and e["target"] in m.fields),None)
        if child is not None and parent is not None:
            links.append(dict(child=child,parent=parent,key=e["key"],target=e["target"],label=e["label"]))
    return dict(title=plan.title.strip(),about=plan.about.strip(),modules=modules,links=links,
                tabs=[t for t in TABS if t in plan.tabs])


def db_path(key):
    if not re.fullmatch("[a-f0-9]{64}",key):
        fail("Lien d’application invalide.",404)
    folder=Path(os.environ.get("SHEETFORGE_APPS_DIR",Path.home()/".sheetforge"/"apps"))
    return folder.resolve()/(sha256(key.encode()).hexdigest()+".sqlite3")


@contextmanager
def opened(key,write):
    path=db_path(key)
    if not cloud.enabled():
        if not path.is_file():
            fail("Application introuvable sur cette machine.",404)
        with closing(sqlite3.connect(path.as_uri()+"?mode=rw",uri=True)) as db,db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
        return
    found=cloud.load(key)
    if not found:
        fail("Application introuvable.",404)
    version,data=found
    with closing(cloud.unpack(data)) as db:
        with db:
            db.execute("BEGIN")
            yield db
        if write:
            new=db.execute("SELECT version FROM app").fetchone()[0]
            # Nothing is kept unless Supabase still has the version that was read.
            if not cloud.save(key,version,new,db):
                fail("Données modifiées ailleurs. Recharge la page.",409)


@contextmanager
def session(key,write=False):
    with opened(key,write) as db:
        db.create_function("fold",1,lambda s:norm(s or ""))
        result=db.execute("SELECT config,version FROM app").fetchone()
        if not result:
            fail("Application supprimée.",404)
        yield db,json.loads(result[0]),result[1]


def owned_key(x_app_key:str=Header(...),user=Depends(current_user)):
    """The link identifies an app. Only its owner's session opens it."""
    path=db_path(x_app_key)
    if not cloud.enabled() and not path.is_file():
        fail("Application introuvable.",404)
    owner=owners.app_owner(x_app_key)
    if owner is None and cloud.enabled():
        fail("Application introuvable.",404)
    if owner is None:
        fail("Cette application n’est rattachée à aucun compte.",409)
    if owner!=user["id"]:
        fail("Application introuvable.",404)
    return x_app_key


def compute(fields,row):
    data=dict(zip([x["name"] for x in fields],row))
    for i,x in enumerate(fields):
        r=x["rule"]
        if r:
            v=data[r["input"]]
            row[i]=(r["true_value"] if SUPPORTED_OPERATORS[r["operator"]](v,r["current_threshold"])
                    else r["false_value"]) if numeric(v) else None
    return row


def packed(row):
    return json.dumps(row,ensure_ascii=False,allow_nan=False),norm(" ".join(str(x) for x in row if x is not None))


def fill(db,spec,frames):
    db.executescript("""
        CREATE TABLE app(config TEXT NOT NULL,version INTEGER NOT NULL);
        CREATE TABLE records(id INTEGER PRIMARY KEY AUTOINCREMENT,module INTEGER,source INTEGER,data TEXT,search TEXT);
        CREATE INDEX by_module ON records(module,id);
    """)
    db.execute("INSERT INTO app VALUES (?,1)",(json.dumps(spec,ensure_ascii=False),))
    for i,m in enumerate(spec["modules"]):
        f=frames[m["sheet"]]
        columns=[c["name"] for c in m["fields"]]
        values=f[columns].itertuples(index=False,name=None)
        def rows():
            for line,row in zip(f.attrs["excel_rows"],values):
                data=[None if line in f.attrs["fallback_rows"].get(c,()) else clean(v) for c,v in zip(columns,row)]
                yield i,line,*packed(compute(m["fields"],data))
        db.executemany("INSERT INTO records(module,source,data,search) VALUES(?,?,?,?)",rows())


@router.post("/generate",dependencies=[Depends(remember_account),Depends(paced)])
def generate(file:UploadFile=File(...),header_row:int|None=Form(None,ge=0),blueprint:str|None=Form(None,max_length=100000),
             user=Depends(current_user)):
    limits.room_for_app(user["id"])
    raw=file.file.read(MAX_FILE_SIZE+1)
    if len(raw)>MAX_FILE_SIZE:
        fail("Maximum 5 Mo.",413)
    try:
        name=file.filename or ""
        key=business.key_of(raw,header_row)
        about=business.known(key)
        if not about and not blueprint:
            about=business.read(key,catalog(name,raw,header_row),discover(name,raw,header_row,False)["tables"])[0]
        proposal,frames=propose(name,raw,header_row,about)
        if not blueprint:
            return proposal
        plan=Blueprint.model_validate_json(blueprint)
        spec=compile_app(plan,proposal)
    except (ValueError,ValidationError,BadZipFile,ParseError,InvalidFileException,KeyError,IndexError) as exc:
        raise HTTPException(422,"Classeur ou configuration invalide.") from exc
    key=secrets.token_hex(32)
    if cloud.enabled():
        with closing(sqlite3.connect(":memory:")) as db:
            with db:
                fill(db,spec,frames)
            if not cloud.create(key,user["id"],spec["title"],limits.apps_limit(),db):
                raise limits.too_many_apps()
        return {"key":key}
    path=db_path(key)
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    path.touch(mode=0o600,exist_ok=False)
    try:
        with closing(sqlite3.connect(path)) as db,db:
            fill(db,spec,frames)
        if not owners.attach_app(key,user["id"],spec["title"],limits.apps_limit()):
            raise limits.too_many_apps()
        return {"key":key}
    except Exception:
        path.unlink(missing_ok=True)
        raise


def module(spec,index):
    if not 0<=index<len(spec["modules"]):
        fail("Module introuvable.",404)
    return spec["modules"][index]


def expr(m,name):
    index=[f["name"] for f in m["fields"]].index(name)
    return f"json_extract(data,'$[{index}]')"


@router.get("/mine")
def mine(response:Response,user=Depends(current_user)):
    response.headers["Cache-Control"]="no-store"
    return owners.user_apps(user["id"])


@router.post("/claim")
def claim(x_app_key:str=Header(...),user=Depends(current_user)):
    """Attach an app created before accounts existed. Its secret link is the proof."""
    with session(x_app_key) as (_,spec,_version):
        title=spec["title"]
    if not owners.attach_app(x_app_key,user["id"],title) and owners.app_owner(x_app_key)!=user["id"]:
        fail("Application introuvable.",404)
    return {"key":x_app_key}


@router.get("/current")
def current(x_app_key:str=Depends(owned_key)):
    with session(x_app_key) as (_,spec,version):
        return {"tabs":TABS,**spec,"version":version}


class Settings(Strict):
    version:int
    title:str=Field(min_length=1,max_length=120)
    about:str=Field("",max_length=700)
    modules:list[str]=Field(min_length=1,max_length=10)
    tabs:list[Tab]=Field(max_length=3)


@router.post("/settings")
def configure(req:Settings,x_app_key:str=Depends(owned_key)):
    """Names and tabs only. The fields, rules and records stay as approved."""
    titles=[t.strip() for t in req.modules]
    if not req.title.strip() or any(not 1<=len(t)<=72 for t in titles):
        fail("Donne un nom à l’application et à chaque module, 72 caractères au maximum par module.")
    with session(x_app_key,True) as (db,spec,version):
        if req.version!=version:
            fail("Données modifiées ailleurs. Recharge la page.",409)
        if len(titles)!=len(spec["modules"]):
            fail("Modules incomplets.")
        for m,title in zip(spec["modules"],titles):
            m["title"]=title
        spec.update(title=req.title.strip(),about=req.about.strip(),tabs=[t for t in TABS if t in req.tabs])
        db.execute("UPDATE app SET config=?,version=version+1",(json.dumps(spec,ensure_ascii=False),))
        result={**spec,"version":version+1}
    owners.rename_app(x_app_key,result["title"])
    return result


@router.get("/linked")
def linked(index:int,id:int,x_app_key:str=Depends(owned_key)):
    """Records joined to one record by the approved links, ten at most for each link."""
    with session(x_app_key) as (db,spec,_version):
        m=module(spec,index)
        record=db.execute("SELECT data FROM records WHERE module=? AND id=?",(index,id)).fetchone()
        if not record:
            fail("Fiche absente.",404)
        data=json.loads(record[0])
        fields=[f["name"] for f in m["fields"]]
        found=[]
        for edge in spec["links"]:
            for here,mine,there,theirs in (("child","key","parent","target"),("parent","target","child","key")):
                if edge[here]!=index or data[fields.index(edge[mine])] is None:
                    continue
                other=module(spec,edge[there])
                base=" FROM records WHERE module=? AND "+expr(other,edge[theirs])+"=?"
                args=(edge[there],data[fields.index(edge[mine])])
                rows=[dict(id=i,source=s,values=json.loads(d)) for i,s,d in
                      db.execute("SELECT id,source,data"+base+" ORDER BY id LIMIT 10",args)]
                names={}
                for field,(_column,known) in linked_names(db,spec,edge[there],expr).items():
                    at=[f["name"] for f in other["fields"]].index(field)
                    names[field]={c:known[c] for c in {str(x["values"][at]) for x in rows} if c in known}
                found.append(dict(index=edge[there],field=edge[theirs],parent=there=="parent",
                                  total=db.execute("SELECT count(*)"+base,args).fetchone()[0],rows=rows,names=names))
        return found


@router.get("/rows")
def browse(index:int,page:int=0,q:str="",category:str="",period:str="",sort:int=-1,descending:bool=False,x_app_key:str=Depends(owned_key)):
    if page<0 or page>MAX_ROWS or len(q)>500:
        fail("Recherche ou page invalide.")
    with session(x_app_key) as (db,spec,version):
        m=module(spec,index)
        base=" FROM records WHERE module=?"
        args=[index]
        names=linked_names(db,spec,index,expr)
        if q.strip():
            clause,values=searching(db,m,names,q,expr)
            base+=clause
            args+=values
        group=f"coalesce(CAST({expr(m,m['group'])} AS TEXT),'(vide)')" if m["group"] else None
        options=[]
        if group:
            options=[r[0] for r in db.execute(f"SELECT DISTINCT {group} FROM records WHERE module=? ORDER BY 1 LIMIT 100",(index,))]
            if category:
                base+=f" AND {group}=?"
                args.append(category)
        date_field=next((f["name"] for f in m["fields"] if f["kind"]=="date"),None)
        periods=[]
        month=None
        if date_field:
            db.create_function("sf_month",1,month_key,deterministic=True)
            month=f"sf_month({expr(m,date_field)})"
            periods=[k for k, in db.execute(f"SELECT DISTINCT {month} FROM records WHERE module=? ORDER BY 1 DESC",(index,)) if k]
        if period:
            if not month or period not in periods:
                fail("Mois indisponible.")
            base+=f" AND {month}=?"
            args.append(period)
        if not -1<=sort<len(m["fields"]):
            fail("Colonne de tri inconnue.")
        order=expr(m,m["fields"][sort]["name"]) if sort>=0 else "id"
        if sort>=0 and m["fields"][sort]["name"] in names:
            shown=names[m["fields"][sort]["name"]][1]
            db.create_function("sf_name",1,lambda v:norm(shown.get(v,v or "")),deterministic=True)
            order=f"sf_name(CAST({order} AS TEXT))"
        order+=(" DESC" if descending else " ASC")+",id"
        metric="count(*)"
        valid="count(*)"
        if m["agg"]!="count":
            col=expr(m,m["measure"])
            metric=("sum" if m["agg"]=="sum" else "avg")+f"({col})"
            valid=f"count({col})"
        total,value,filled=db.execute(f"SELECT count(*),{metric},{valid}"+base,args).fetchone()
        bars=[]
        if group:
            bars=[dict(name=k,value=v) for k,v in db.execute(f"SELECT {group},{metric}"+base+" GROUP BY 1 ORDER BY 2 DESC,1 LIMIT 8",args)]
        dashboard=summary(db,spec,index,lambda key:expr(m,key),base,args,metric,group,total,month)
        dashboard.update(periods=periods,date=date_field)
        rows=[dict(id=i,source=s,values=json.loads(data)) for i,s,data in db.execute(
            "SELECT id,source,data"+base+f" ORDER BY {order} LIMIT 25 OFFSET ?",[*args,page*25])]
        # Codes stay in the rows and the filter. Only what is displayed uses the names.
        def rename(items,key):
            known=names[key][1] if key in names else {}
            return [{**x,"name":known.get(x["name"],x["name"])} for x in items]
        dashboard["distribution"]=rename(dashboard["distribution"],m["group"])
        dashboard["breakdown"]=rename(dashboard["breakdown"],dashboard["dimension"])
        bars=rename(bars,m["group"])
        used={}
        for i,f in enumerate(m["fields"]):
            if f["name"] in names:
                known=names[f["name"]][1]
                codes={str(r["values"][i]) for r in rows}|(set(options) if f["name"]==m["group"] else set())
                used[f["name"]]={c:known[c] for c in codes if c in known}
        options.sort(key=lambda c:norm(used.get(m["group"],{}).get(c,c)))
        return dict(dashboard=dashboard,total=total,value=value,filled=filled,rows=rows,bars=bars,options=options,names=used,version=version)


class Change(Strict):
    index:int
    version:int
    action:Literal["add","edit","delete"]
    id:int|None=None
    values:list[str]=Field(default_factory=list,max_length=64)
    confirmed:bool=False


def parse_field(field,value):
    v=value.strip()
    if not v:
        if field["key"]:
            fail(field["name"]+" est obligatoire.")
        return None
    if len(v)>32767 or v.startswith("=") or re.search(r"[\x00-\x08\x0b-\x0c\x0e-\x1f]",v):
        fail("Valeur non autorisée pour "+field["name"])
    try:
        if field["kind"]=="number":
            result=float(v.replace(",","."))
            if not math.isfinite(result):
                raise ValueError
            return result
        if field["kind"]=="date":
            if re.fullmatch(r"\d{4}-\d{2}",v):
                datetime.strptime(v,"%Y-%m")
            else:
                datetime.fromisoformat(v)
        if field["kind"]=="bool":
            if v.lower() not in ("true","false","vrai","faux"):
                raise ValueError
            return v.lower() in ("true","vrai")
    except ValueError:
        fail("Format incorrect pour "+field["name"])
    return v if field["key"] else value


@router.post("/records")
def change(req:Change,x_app_key:str=Depends(owned_key)):
    if not req.confirmed:
        fail("Confirmation requise.",409)
    with session(x_app_key,True) as (db,spec,version):
        if req.version!=version:
            fail("Données modifiées ailleurs. Recharge la page.",409)
        m=module(spec,req.index)
        if not m["editable"]:
            fail("Module en lecture seule.",403)
        old=None
        if req.action!="add":
            record=db.execute("SELECT data FROM records WHERE module=? AND id=?",(req.index,req.id)).fetchone()
            if not record:
                fail("Fiche absente.",404)
            old=json.loads(record[0])
        if req.action=="delete":
            for edge in spec["links"]:
                if edge["parent"]==req.index:
                    child=module(spec,edge["child"])
                    pos=[c["name"] for c in m["fields"]].index(edge["target"])
                    if db.execute("SELECT 1 FROM records WHERE module=? AND "+expr(child,edge["key"])+"=? LIMIT 1",(edge["child"],old[pos])).fetchone():
                        fail("Cette fiche possède encore des enregistrements liés.")
            db.execute("DELETE FROM records WHERE id=?",(req.id,))
        else:
            if len(req.values)!=len(m["fields"]):
                fail("Champs incomplets.")
            row=[]
            for j,(field,v) in enumerate(zip(m["fields"],req.values)):
                if field["rule"]:
                    row.append(None)
                    continue
                if old and v==str(old[j]):
                    val=old[j]
                else:
                    val=parse_field(field,v)
                if field["key"]:
                    if old is not None and old[j]!=val:
                        fail("Clé protégée.")
                    if db.execute("SELECT 1 FROM records WHERE module=? AND "+expr(m,field["name"])+"=? AND id!=? LIMIT 1",
                                  (req.index,val,req.id if old else -1)).fetchone():
                        fail("Identifiant déjà utilisé.")
                for edge in spec["links"]:
                    if edge["child"]==req.index and edge["key"]==field["name"]:
                        parent=module(spec,edge["parent"])
                        if not db.execute("SELECT 1 FROM records WHERE module=? AND "+expr(parent,edge["target"])+"=? LIMIT 1",
                                          (edge["parent"],val)).fetchone():
                            fail("Référence absente · "+edge["label"])
                row.append(val)
            if all(x is None for x in row):
                fail("Fiche vide.")
            data,search=packed(compute(m["fields"],row))
            if old:
                db.execute("UPDATE records SET data=?,search=? WHERE id=?",(data,search,req.id))
            else:
                if db.execute("SELECT count(*) FROM records").fetchone()[0]>=MAX_ROWS:
                    fail("Limite de 10 000 lignes atteinte.")
                db.execute("INSERT INTO records(module,data,search) VALUES(?,?,?)",(req.index,data,search))
        db.execute("UPDATE app SET version=version+1")
        return {"version":version+1}


@router.get("/export")
def export(x_app_key:str=Depends(owned_key)):
    with session(x_app_key) as (db,spec,version):
        book=Workbook(write_only=True)
        def literal(ws,value):
            cell=WriteOnlyCell(ws,value)
            if isinstance(value,str):
                cell.data_type="s"
            return cell
        for i,m in enumerate(spec["modules"]):
            ws=book.create_sheet(m["sheet"])
            ws.append([literal(ws,x["name"]) for x in m["fields"]])
            for data, in db.execute("SELECT data FROM records WHERE module=? ORDER BY id",(i,)):
                ws.append([literal(ws,v) for v in json.loads(data)])
        buf=BytesIO()
        book.save(buf)
        return Response(buf.getvalue(),media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Cache-Control":"no-store","X-App-Version":str(version)})


def erase(key):
    """Delete an app. Can be repeated after an interruption."""
    path=db_path(key)
    if not cloud.enabled() and path.is_file():
        try:
            # Empty first: the content is gone even if the file is still in use.
            with closing(sqlite3.connect(path)) as db,db:
                db.execute("DELETE FROM records")
                db.execute("DELETE FROM app")
        except sqlite3.DatabaseError:
            pass
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            raise HTTPException(503,"Une application est en cours d’utilisation. Réessaie dans un instant.") from exc
    owners.detach_app(key)


@router.delete("/current")
def remove(confirmed:bool=False,x_app_key:str=Depends(owned_key)):
    if not confirmed:
        fail("Confirmation requise.",409)
    erase(x_app_key)
    return {"deleted":True}


class ExploreRequest(Strict):
    index:int
    version:int
    measure:str=""
    group:str=""
    other:str=""
    date:str=""
    agg:Literal["sum","mean","count"]="count"
    start:str=""
    end:str=""
    q:str=Field("",max_length=500)
    category:str=Field("",max_length=32767)
    threshold:float|None=None
    explain:bool=False


@router.post("/explore",dependencies=[Depends(remember_account)])
def explore_module(req:ExploreRequest,x_app_key:str=Depends(owned_key)):
    from ..services.exploration import explore, interpret
    with session(x_app_key) as (db,spec,version):
        if req.version!=version:
            fail("Données modifiées. Recharge l’application pour actualiser les résultats.",409)
        m=module(spec,req.index)
        fields={f["name"]:f for f in m["fields"]}
        for key in (req.measure,req.other,req.group,req.date):
            if key and key not in fields:
                fail("Champ non approuvé.")
        for key in (req.measure,req.other):
            if key and fields[key]["role"]!="mesure":
                fail("Sélectionne une mesure numérique.")
        if req.agg!="count" and not req.measure:
            fail("Sélectionne une mesure.")
        if req.date and fields[req.date]["kind"]!="date":
            fail("Sélectionne une date.")
        if req.other and req.other==req.measure:
            fail("Sélectionne deux mesures distinctes.")
        if req.start and req.end and req.start>=req.end:
            fail("La période de départ doit précéder celle d’arrivée.")
        columns=[expr(m,k) if k else "NULL" for k in (req.measure,req.other,req.group,req.date)]
        sql="SELECT id,source,"+",".join(columns)+" FROM records WHERE module=?"
        args=[req.index]
        names=linked_names(db,spec,req.index,expr)
        naming_column,shown=names.get(req.group,("",{}))
        if req.q.strip():
            clause,values=searching(db,m,names,req.q,expr)
            sql+=clause
            args+=values
        if req.category:
            if not m["group"]:
                fail("Catégorie absente.")
            sql+=" AND coalesce(CAST("+expr(m,m["group"])+" AS TEXT),'(vide)')=?"
            args.append(req.category)
        points=[(i,s,x,y,shown.get(str(g),str(g)) if g is not None else "(vide)",month_key(d))
                for i,s,x,y,g,d in db.execute(sql,args)]
    try:
        report=explore(points,req,req.agg,req.measure,req.group,req.other,req.date,heading(req.group,bool(shown),fields))
        json.dumps(report,allow_nan=False)
    except (ValueError,OverflowError):
        fail("Valeurs trop grandes pour un calcul fiable.")
    if req.explain:
        return interpret(report,spec,m,points if personal(req.group) or personal(naming_column) else ())
    return report
