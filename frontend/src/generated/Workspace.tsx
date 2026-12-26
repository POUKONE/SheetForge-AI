import {useEffect,useState} from "react";
import {ArrowLeft,ChartColumn,LayoutDashboard,Settings2,Sparkles,Table2} from "lucide-react";
import DataQuestions from "../components/ui/DataQuestions";
import {analyzeWorkbook} from "../services/api";
import type {SheetProfile} from "../types/workbook";
import {ApiError,call,saveExcel,TABS,type AppInfo} from "./model";
import ModuleView,{type Focus} from "./Records";
import Settings from "./Settings";
import "./workspace.css";

const PAGES=[
  {id:"overview",name:"Accueil",Icon:LayoutDashboard},
  {id:"records",name:"Fiches",Icon:Table2},
  {id:"analytics",name:"Analyses",Icon:ChartColumn},
  {id:"assistant",name:"Assistant",Icon:Sparkles},
  {id:"settings",name:"Réglages",Icon:Settings2},
] as const;

function Logo(){return <span className="sheetforge-logo" aria-hidden="true"><span/><span/><span/></span>}

/** `view` and `index` come from the address, so the browser's back button and a refresh keep the place. */
export default function Workspace({appKey,view="overview",index}:{appKey:string;view?:string;index:number}){
  const [app,setApp]=useState<AppInfo>();
  const [error,setError]=useState("");
  const [orphan,setOrphan]=useState(false);
  const [focus,setFocus]=useState<Focus>();
  const [asked,setAsked]=useState(false);
  const [revision,setRevision]=useState(0);
  const [snapshot,setSnapshot]=useState<{revision:number;file:File;sheets:SheetProfile[]}>();
  useEffect(()=>{
    let live=true;
    call<AppInfo>(appKey,"current").then(r=>{if(live)setApp(r)}).catch(e=>{if(live){setError(e.message);setOrphan(e instanceof ApiError&&e.status===409)}});
    return ()=>{live=false};
  },[appKey]);
  const pages=PAGES.filter(p=>p.id==="overview"||p.id==="settings"||(app?.tabs??TABS).includes(p.id));
  const page=pages.some(p=>p.id===view)?view:"overview";
  const at=app&&index<app.modules.length?index:0;
  const chatting=page==="assistant"&&!!app;
  if(chatting&&!asked)setAsked(true);
  const stale=snapshot?.revision!==revision;
  // The chat reads the current records: export them again after a change.
  useEffect(()=>{
    if(!chatting||!stale)return;
    let live=true;
    setError("");
    call<File>(appKey,"export").then(async file=>{
      const report=await analyzeWorkbook(file,1);
      if(live)setSnapshot({revision,file,sheets:report.data_profile.sheets});
    }).catch(e=>{if(live)setError(e.message)});
    return ()=>{live=false};
  },[appKey,chatting,stale,revision]);
  useEffect(()=>{
    const before=document.title;
    if(app)document.title=app.title+" · SheetForge";
    return ()=>{document.title=before};
  },[app]);
  function go(next:string,i=at,target?:Focus){
    setFocus(target);setError("");
    window.location.hash="#/app/"+appKey+"/"+next+"/"+i;
    window.scrollTo(0,0);
  }
  async function exportFile(){
    try{await saveExcel(appKey,app!.title)}catch(e){setError((e as Error).message)}
  }
  async function claim(){
    try{
      await call(appKey,"claim","POST");
      setApp(await call<AppInfo>(appKey,"current"));
      setError("");setOrphan(false);
    }catch(e){setError((e as Error).message)}
  }
  if(!app)return <main className="ui account-page"><a href="#/">Retour à SheetForge</a><p role={error?"alert":"status"}>{error||"Ouverture de l’application…"}</p>
    {orphan&&<><p>Elle a été créée avant l’arrivée des comptes. Une fois rattachée, toi seul pourras l’ouvrir.</p><button className="ui-btn primary" onClick={claim}>Rattacher à mon compte</button></>}</main>;
  const has=(id:string)=>pages.some(p=>p.id===id);
  const nav=pages.map(({id,name,Icon})=><button key={id} aria-current={page===id?"page":undefined} onClick={()=>go(id)}><Icon size={19}/><span>{name}</span></button>);
  return <div className={"ui ws"+(chatting?" ws-full":"")}>
    <aside className="ws-side">
      <a className="ws-brand" href="#/" title="Retour à SheetForge"><Logo/><b>{app.title}</b></a>
      <nav aria-label="Onglets">{nav}</nav>
      {app.modules.length>1&&page!=="settings"&&!chatting&&<nav aria-label="Modules"><p>Modules</p>
        {app.modules.map((m,i)=><button key={m.sheet} aria-current={i===at?"true":undefined} onClick={()=>go(page,i)}><span>{m.title}</span></button>)}</nav>}
      <a className="ws-back" href="#/"><ArrowLeft size={16}/> SheetForge</a>
    </aside>
    <header className="ws-top"><a href="#/" aria-label="Retour à SheetForge"><Logo/></a><b>{app.title}</b></header>
    <main>
      {error&&<p role="alert" className="ui-alert" style={{margin:16}}>{error}</p>}
      {asked&&<div className="ws-chat" hidden={!chatting}>{snapshot?<DataQuestions file={snapshot.file} sheets={snapshot.sheets} headerRow={1} waiting={stale?"Je relis tes dernières modifications…":undefined}/>:
        !error&&<p role="status" className="ui-soft" style={{padding:24}}>Je lis les fiches de l’application…</p>}</div>}
      {page==="settings"?<Settings appKey={appKey} saved={setApp} exportFile={()=>void exportFile()}/>:
      !chatting&&<ModuleView key={at+":"+(focus?.index===at?focus.row.id:"")} app={app} index={at} appKey={appKey} view={page} focus={focus?.index===at?focus.row:undefined}
        changed={()=>setRevision(x=>x+1)} go={(next,i)=>go(next,i)} ask={has("assistant")?()=>go("assistant"):undefined} explore={has("analytics")?()=>go("analytics"):undefined}
        reach={f=>go(has("records")?"records":page,f.index,f)}/>}
    </main>
    <nav className="ws-bottom" aria-label="Onglets">{nav}</nav>
  </div>;
}
