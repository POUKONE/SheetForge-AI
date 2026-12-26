import {useEffect,useState} from "react";
import {Download,Trash2} from "lucide-react";
import {call,heading,TABS,type AppInfo,type Tab} from "./model";

const NAMES:Record<Tab,string>={records:"Fiches",analytics:"Analyses",assistant:"Assistant"};

export default function Settings({appKey,saved,exportFile}:{appKey:string;saved:(app:AppInfo)=>void;exportFile:()=>void}){
  const [app,setApp]=useState<AppInfo>();
  const [error,setError]=useState("");
  const [done,setDone]=useState(false);
  const [busy,setBusy]=useState(false);
  const [removing,setRemoving]=useState(false);
  useEffect(()=>{
    let live=true;
    // Read again: the version changes with each saved record.
    call<AppInfo>(appKey,"current").then(r=>{if(live)setApp(r)}).catch(e=>{if(live)setError(e.message)});
    return ()=>{live=false};
  },[appKey]);
  if(!app)return <div className="ws-page"><p role={error?"alert":"status"} className={error?"ui-alert":"ui-soft"}>{error||"Lecture des réglages…"}</p></div>;
  const tabs=app.tabs??TABS;
  function change(next:Partial<AppInfo>){setDone(false);setApp({...app!,...next})}
  async function save(){
    setBusy(true);setError("");
    try{
      const next=await call<AppInfo>(appKey,"settings","POST",{version:app!.version,title:app!.title,about:app!.about??"",modules:app!.modules.map(m=>m.title),tabs});
      setApp(next);saved(next);setDone(true);
    }catch(e){setError((e as Error).message)}finally{setBusy(false)}
  }
  async function remove(){
    setBusy(true);setError("");
    try{await call(appKey,"current?confirmed=true","DELETE");window.location.replace("#/")}catch(e){setError((e as Error).message);setBusy(false)}
  }
  return <div className="ws-page ws-narrow">
    <header className="ws-head"><h1>Réglages</h1></header>
    <form className="ui-card ui-stack" onSubmit={e=>{e.preventDefault();void save()}}>
      <label className="ui-field">Nom de l’application<input className="ui-input" required maxLength={120} value={app.title} onChange={e=>change({title:e.target.value})}/></label>
      <label className="ui-field">À quoi elle sert<textarea className="ui-input" rows={3} maxLength={700} value={app.about??""} onChange={e=>change({about:e.target.value})}/></label>
      <fieldset className="ui-stack"><h3>Onglets affichés</h3><div className="ui-row" style={{gap:"12px 26px"}}>
        {(["records","analytics","assistant"] as const).map(t=><label className="ui-check" key={t}><input type="checkbox" checked={tabs.includes(t)} onChange={e=>change({tabs:TABS.filter(x=>x===t?e.target.checked:tabs.includes(x))})}/>{NAMES[t]}</label>)}</div></fieldset>
      <fieldset className="ui-stack"><h3>Noms des modules</h3>
        {app.modules.map((m,i)=><label className="ui-field" key={m.sheet}><small>Feuille {m.sheet}</small><input className="ui-input" required maxLength={72} value={m.title}
          onChange={e=>change({modules:app.modules.map((x,j)=>i===j?{...x,title:e.target.value}:x)})}/></label>)}</fieldset>
      {error&&<p role="alert" className="ui-alert">{error}</p>}
      <div className="ui-row"><button className="ui-btn primary" disabled={busy}>Enregistrer</button>{done&&<span role="status" className="ui-soft">Réglages enregistrés.</span>}</div>
    </form>
    <section className="ui-card ui-stack"><h2>Structure et règles</h2>
      {app.modules.map(m=><details key={m.sheet}><summary><b>{m.title}</b> <span className="ui-soft">· {m.editable?"modifiable":"lecture seule"}</span></summary>
        <p className="ui-soft">{m.grain}</p><p className="ui-soft">{m.fields.map(f=>heading(f.name)).join(", ")}</p>
        {m.fields.filter(f=>f.formula).map(f=><p className="ui-soft" key={f.name}>{heading(f.name)} · {f.rule?f.rule.input+" "+f.rule.operator+" "+f.rule.current_threshold+" → "+f.rule.true_value+" / "+f.rule.false_value:"valeurs figées"}</p>)}</details>)}
      {app.links.map(l=><p className="ui-soft" key={l.label}>{l.label}</p>)}</section>
    <section className="ui-card ui-stack"><h2>Données</h2>
      <p className="ui-soft">Télécharge toutes les fiches, avec tes modifications, dans un classeur Excel.</p>
      <div className="ui-row"><button className="ui-btn" onClick={exportFile}><Download size={17}/> Exporter en Excel</button>
        {!removing&&<button className="ui-btn danger" onClick={()=>setRemoving(true)}><Trash2 size={17}/> Supprimer l’application</button>}</div>
      {removing&&<div className="ui-alert ui-stack" role="alert"><p>Supprimer définitivement cette application et toutes ses fiches ? Exporte-les d’abord si tu veux les garder.</p>
        <div className="ui-row"><button className="ui-btn" disabled={busy} onClick={()=>setRemoving(false)}>Annuler</button><button className="ui-btn danger" disabled={busy} onClick={()=>void remove()}>Supprimer définitivement</button></div></div>}
    </section>
  </div>;
}
