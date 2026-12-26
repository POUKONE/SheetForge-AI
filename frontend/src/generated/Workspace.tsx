import {useEffect,useState} from "react";
import {ArrowLeft,ArrowRight,SlidersHorizontal,Download,Sparkles,LayoutDashboard,Table2,ArrowUpDown,Zap,Database,ChartColumn,Plus,Search,Trash2,X} from "lucide-react";
import DataQuestions from "../components/ui/DataQuestions";
import {analyzeWorkbook} from "../services/api";
import type {SheetProfile} from "../types/workbook";
import {ApiError,call,format,heading,named,print,type AppInfo,type Module,type Names,type Row} from "./model";
import Analytics from "./Analytics";
import Dashboard,{type Report} from "./Dashboard";
import "./studio.css";
import "./dashboard.css";

function preview(m:Module,values:string[],field:number){
  const rule=m.fields[field].rule;
  if(!rule)return "—";
  const raw=values[m.fields.findIndex(f=>f.name===rule.input)]?.trim();
  if(!raw)return "—";
  const n=Number(raw.replace(",","."));
  if(!Number.isFinite(n))return "Valeur à vérifier";
  const t=rule.current_threshold;
  const comparisons:Record<string,boolean>={"<":n<t,"<=":n<=t,">":n>t,">=":n>=t,"=":n===t,"<>":n!==t};
  return comparisons[rule.operator]?rule.true_value:rule.false_value;
}

function Editor({m,names,row,save,close,busy}:{m:Module;names?:Names;row:Row;save:(values:string[],remove:boolean)=>void;close:()=>void;busy:boolean}){
  const [values,set]=useState(m.fields.map((_,i)=>String(row.values[i]??"")));
  const [review,setReview]=useState<"save"|"delete"|null>(null);
  return <section className="sf-panel sf-editor">
    <div className="sf-row"><h2>{row.id?"Fiche #"+row.id:"Nouvelle fiche"}</h2><button disabled={busy} onClick={close} aria-label="Fermer"><X size={17}/></button></div>
    <p>{row.source?"Source · "+m.sheet+" · ligne Excel "+row.source:"Fiche ajoutée dans l’application"}</p>
    <fieldset disabled={busy}>
      {review==="delete"?<p role="alert">Supprimer définitivement cette fiche ? Ton fichier Excel d’origine ne change pas.</p>:
      <div className="sf-options">{m.fields.map((f,i)=>{
        const fixed=!m.editable||!!review||f.rule||(row.id&&f.key);
        const changed=values[i]!==String(row.values[i]??"");
        return <label key={f.name}>{heading(f.name,names,m.fields)} {f.key?"· clé":f.rule?"· calculé":""}{names?.[f.name]?.[values[i]]?" · "+names[f.name][values[i]]:""}
          {fixed?<span className="sf-data">{review&&changed&&<del>{print(row.values[i]??null)} → </del>}{f.rule&&(review||!row.id)?(row.id?print(row.values[i])+" → ":"")+preview(m,values,i):values[i]||"—"}</span>:
          <input value={values[i]} placeholder={f.kind==="date"?"AAAA-MM-JJ":f.kind==="number"?"Nombre":f.kind==="bool"?"vrai / faux":"Texte"}
           onChange={e=>set(values.map((v,j)=>j===i?e.target.value:v))}/>}</label>;
      })}</div>}
      {m.editable&&<div className="sf-row">
        {review?<><button onClick={()=>setReview(null)}>Annuler</button><button className="primary" onClick={()=>save(values,review==="delete")}>{review==="delete"?"Confirmer la suppression":"Confirmer l’enregistrement"}</button></>:
        <>{row.id>0&&<button className="danger" onClick={()=>setReview("delete")}><Trash2 size={15}/> Supprimer</button>}
          <button className="primary" onClick={()=>setReview("save")}>Vérifier la saisie <ArrowRight size={16}/></button></>}
      </div>}
    </fieldset>
  </section>;
}

function Records({app,index,appKey,onChange,ask,view,switchTo,openView}:{openView:(view:string)=>void;switchTo:(i:number)=>void;ask:()=>void;view:string;app:AppInfo;index:number;appKey:string;onChange:()=>void}){
  const m=app.modules[index];
  const [search,showSearch]=useState(false);
  const [q,setQ]=useState("");
  const [category,setCategory]=useState("");
  const [page,setPage]=useState(0);
  const [data,setData]=useState<Report>();
  const [names,setNames]=useState<Names>();
  const [period,setPeriod]=useState("");
  const [sort,setSort]=useState(-1);
  const [desc,setDesc]=useState(false);
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  const [edit,setEdit]=useState<Row>();
  const [editVersion,setEditVersion]=useState(0);
  function beginEdit(row:Row){if(data){setEditVersion(data.version);setEdit(row)}}
  const [tick,refresh]=useState(0);
  useEffect(()=>{
    let live=true;
    setError("");setData(undefined);
    const id=setTimeout(()=>{
      const args=new URLSearchParams({index:String(index),page:String(view==="records"?page:0),q,category,period:view==="analytics"?"":period,sort:String(view==="records"?sort:-1),descending:String(view==="records"?desc:true)});
      call<Report>(appKey,"rows?"+args).then(r=>{if(live){if(!r.dashboard)setError("Le service est en cours de mise à jour. Réessaie dans quelques minutes.");else{setData(r);setNames(r.names)}}}).catch(e=>{if(live)setError(e.message)});
    },180);
    return ()=>{live=false;clearTimeout(id)};
  },[appKey,index,q,category,period,sort,desc,page,tick,view]);
  async function save(values:string[],remove:boolean){
    if(!edit||!data)return;
    setError("");setBusy(true);
    try{
      await call(appKey,"records","POST",{index,version:editVersion,values,confirmed:true,id:edit.id||null,action:remove?"delete":edit.id?"edit":"add"});
      setEdit(undefined);setPage(0);setQ("");setCategory("");setPeriod("");refresh(x=>x+1);onChange();
    }catch(e){setError((e as Error).message)}finally{setBusy(false)}
  }
  return <div className="sf-records">
    <div className="sf-headline">
      <h1>{view==="overview"?app.title:view==="analytics"?"Analyses":m.title}</h1>
      <fieldset disabled={!!edit} className="sf-filter">
        {view!=="analytics"&&(data?.dashboard.periods.length||period)?<select aria-label="Période" value={period} onChange={e=>{setPeriod(e.target.value);setPage(0)}}>
          <option value="">Tous les mois</option>{(data?.dashboard.periods??[period]).map(p=><option key={p}>{p}</option>)}</select>:null}
        {m.group&&<select aria-label={heading(m.group,names,m.fields)} value={category} onChange={e=>{setCategory(e.target.value);setPage(0)}}>
          <option value="">{heading(m.group,names,m.fields)} · Tout</option>{(data?.options??(category?[category]:[])).map(s=><option key={s} value={s}>{named(names,m.group,s)}</option>)}</select>}
        <select aria-label="Module actif" value={index} onChange={e=>switchTo(Number(e.target.value))}>
          {app.modules.map((mod,i)=><option key={mod.sheet} value={i}>{mod.title}</option>)}
        </select>
        <button className="circle" aria-expanded={search} title="Rechercher" aria-label="Rechercher" onClick={()=>{showSearch(!search);setQ("");setPage(0)}}><Search size={18}/></button>
      </fieldset>
    </div>
    {view==="overview"&&app.about&&<p>{app.about}</p>}
    {search&&<input className="sf-search" autoFocus aria-label="Recherche" disabled={!!edit} maxLength={500} placeholder="Rechercher une fiche…" value={q} onChange={e=>{setQ(e.target.value);setPage(0)}}/>}
    <div className="sf-rail">
      <button className="circle" title="Structure et règles" aria-label="Structure et règles" onClick={()=>{const el=document.querySelector<HTMLDetailsElement>(".sf62-details");if(el)el.open=!el.open}}><SlidersHorizontal size={19}/></button>
      <button className="circle" title="Assistant IA" aria-label="Assistant IA" onClick={ask}><Sparkles size={19}/></button>
      {view!=="analytics"&&m.editable&&<button className="circle" title="Nouvelle fiche" aria-label="Nouvelle fiche" disabled={!data||!!edit} onClick={()=>beginEdit({id:0,source:null,values:[]})}><Plus size={23}/></button>}
    </div>
    <details className="sf62-details"><summary>Structure et règles à l’import · {m.editable?"Édition":"Lecture seule"}</summary><p>{m.grain}</p>
      {app.links.filter(l=>l.child===index||l.parent===index).map(l=><p key={l.label}>{l.label}</p>)}
      {m.fields.filter(f=>f.formula).map(f=><p key={f.name}>{f.name} · {f.rule?
        f.rule.input+" "+f.rule.operator+" "+f.rule.current_threshold+" → "+f.rule.true_value+" / "+f.rule.false_value:"valeurs figées"}</p>)}</details>
    {error&&<p role="alert">{error}</p>}
    {edit&&<Editor m={m} names={names} row={edit} busy={busy} save={save} close={()=>{setEdit(undefined);setError("")}}/>}
    <fieldset disabled={!!edit}>

      {data?<>{view==="overview"&&<Dashboard m={m} r={data} ask={()=>openView("analytics")}/>}
      {view==="analytics"&&<Analytics appKey={appKey} index={index} version={data.version} m={m} names={names} q={q} category={category} categoryName={named(names,m.group,category)} ask={ask}/>}
      {view!=="analytics"&&      <section className="sf-panel"><h3>{view==="overview"?"Dernières fiches ajoutées · ":""}{m.title} · {format(data.total)} fiches</h3><div className="sf-table"><table><thead><tr><th>Fiche</th>{m.fields.map((f,i)=><th key={f.name} title={f.meaning||undefined} aria-sort={sort!==i?"none":desc?"descending":"ascending"}><button disabled={view==="overview"} onClick={()=>{setSort(i);setDesc(i===sort?!desc:false);setPage(0)}}>{heading(f.name,names,m.fields)} {view==="records"&&(sort===i?(desc?"↓":"↑"):<ArrowUpDown size={13}/>)}</button></th>)}</tr></thead>
        <tbody>{data.rows.slice(0,view==="overview"?5:25).map(r=><tr key={r.id} onClick={()=>{if(!edit)beginEdit(r)}}><td><button onClick={()=>beginEdit(r)}>#{r.id}</button></td>{r.values.map((v,i)=><td key={i} title={names?.[m.fields[i].name]?.[String(v)]?print(v)+" · "+named(names,m.fields[i].name,v):print(v)}>{m.fields[i].name===m.group?<span className={"sf62-badge"+(m.fields[i].rule?.true_value===v?" matched":"")}>{named(names,m.fields[i].name,v)}</span>:named(names,m.fields[i].name,v)}</td>)}</tr>)}</tbody></table></div>
        {!data.total&&<p>Aucune fiche pour cette sélection.</p>}
        {view==="overview"?<div className="sf-row"><button onClick={()=>openView("records")}>Toutes les fiches <ArrowRight size={16}/></button></div>:<div className="sf-row"><span>{format(data.total)} résultats · page {page+1} / {Math.max(1,Math.ceil(data.total/25))}</span>
          <div className="sf-tabs"><button disabled={page===0} onClick={()=>setPage(page-1)} aria-label="Précédent"><ArrowLeft size={16}/></button>
            <button disabled={(page+1)*25>=data.total} onClick={()=>setPage(page+1)} aria-label="Suivant"><ArrowRight size={16}/></button></div></div>}</section>}
      </>:!error&&<p role="status">Lecture des données…</p>}
    </fieldset>
  </div>;
}

export default function Workspace({appKey}:{appKey:string}){
  const [app,setApp]=useState<AppInfo>();
  const [view,setView]=useState("overview");

  const [index,select]=useState(0);
  const [error,setError]=useState("");
  const [orphan,setOrphan]=useState(false);
  const [snapshot,setSnapshot]=useState<{file:File;sheets:SheetProfile[]}>();
  const [loading,setLoading]=useState(false);
  const [chat,setChat]=useState(false);
  const [revision,setRevision]=useState(0);
  useEffect(()=>{
    let live=true;
    call<AppInfo>(appKey,"current").then(r=>{if(live)setApp(r)}).catch(e=>{if(live){setError(e.message);setOrphan(e instanceof ApiError&&e.status===409)}});
    return ()=>{live=false};
  },[appKey]);
  useEffect(()=>{
    if(!chat||snapshot)return;
    let live=true;
    setLoading(true);
    call<File>(appKey,"export").then(async file=>{
      const report=await analyzeWorkbook(file,1);
      if(live)setSnapshot({file,sheets:report.data_profile.sheets});
    }).catch(e=>{if(live)setError(e.message)}).finally(()=>{if(live)setLoading(false)});
    return ()=>{live=false};
  },[appKey,chat,snapshot,revision]);
  async function download(){
    try{
      const file=await call<File>(appKey,"export");
      const a=document.createElement("a");a.href=URL.createObjectURL(file);a.download=file.name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),10000);
    }catch(e){setError((e as Error).message)}
  }
  async function remove(){
    if(!window.confirm("Supprimer définitivement cette application et toutes ses fiches ?"))return;
    try{await call(appKey,"current?confirmed=true","DELETE");window.location.replace("#/")}catch(e){setError((e as Error).message)}
  }
  async function claim(){
    try{
      await call(appKey,"claim","POST");
      setApp(await call<AppInfo>(appKey,"current"));
      setError("");setOrphan(false);
    }catch(e){setError((e as Error).message)}
  }
  function invalidate(){setSnapshot(undefined);setRevision(x=>x+1);setError("")}
  function navigate(next:string,i=index){
    setView(next);select(i);window.scrollTo(0,0);
  }
  function assistant(){setError("");setChat(true);window.scrollTo(0,0)}
  if(!app)return <main className="sf6 sf-runtime"><a href="#/">SheetForge</a><p role={error?"alert":"status"}>{error||"Ouverture de l’application…"}</p>
    {orphan&&<><p>Elle a été créée avant l’arrivée des comptes. Une fois rattachée, toi seul pourras l’ouvrir.</p><button className="primary" onClick={claim}>Rattacher à mon compte</button></>}</main>;
  return <main className="sf6 sf62">
    <header className="sf-top">
      <a href="#/" title="Retour à SheetForge" aria-label="SheetForge"><Zap size={24} strokeWidth={3}/></a>
      <nav>
        <button aria-pressed={view==="overview"} onClick={()=>navigate("overview")}><LayoutDashboard size={17}/>Vue d’ensemble</button>
        <button aria-pressed={view==="analytics"} onClick={()=>navigate("analytics")}><ChartColumn size={18}/>Analyses</button>
        <button aria-pressed={view==="records"} onClick={()=>navigate("records")}><Table2 size={17}/>Fiches</button>
      </nav>
      <div className="sf-brand"><div>SheetForge<small>Application</small></div><Database size={18}/></div>
      <button className="circle" aria-label="Exporter Excel" title="Exporter Excel" onClick={download}><Download size={18}/></button>
      <button className="circle danger" title="Supprimer l’application" aria-label="Supprimer l’application" onClick={remove}><Trash2 size={16}/></button>
    </header>
    <div className="sf62-body">
      {error&&<p role="alert">{error}</p>}
      <div className={chat?"sf-split":""}>{chat&&<aside>
        <div className="sf-row"><h3>Assistant IA</h3><button aria-label="Fermer le chat" onClick={()=>setChat(false)}><X size={18}/></button></div>
        <p>Le chat consulte tous les modules, indépendamment des filtres. Les lignes citées correspondent à l’export actuel.</p>
        <button onClick={invalidate}>Actualiser le chat</button>
        {snapshot?<DataQuestions file={snapshot.file} sheets={snapshot.sheets} headerRow={1}/>:loading&&<p>Préparation du chat…</p>}</aside>}
        <Records key={index} app={app} index={index} appKey={appKey} onChange={invalidate} ask={assistant} view={view} switchTo={i=>navigate(view,i)} openView={navigate}/></div>
    </div>
  </main>;
}
