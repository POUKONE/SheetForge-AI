import {useCallback,useEffect,useRef,useState} from "react";
import {ArrowLeft,ArrowRight,ChartColumn,Check,ChevronDown,LayoutDashboard,LoaderCircle,LockKeyhole,Sparkles,Table2} from "lucide-react";
import {upload} from "../services/api";
import AppPreview from "./AppPreview";
import {DEMO_ABOUT,DEMO_FILE,DEMO_MODULES,DEMO_TITLE} from "./demo";
import {format,heading,TABS,type Module,type Proposal,type Tab} from "./model";
import "./builder.css";

type Draft=Omit<Module,"fields">&{fields:string[];enabled:boolean};
const STEPS=["Application","Données","Vérification"];
const CHOICES=[
  {id:"records",name:"Fiches",text:"Chercher, trier, ajouter et modifier",Icon:Table2},
  {id:"analytics",name:"Analyses",text:"Comparer les périodes et repérer les écarts",Icon:ChartColumn},
  {id:"assistant",name:"Assistant",text:"Poser des questions sur les données",Icon:Sparkles},
] as const;
const metric=(d:Draft)=>d.agg==="count"||!d.measure?"":(d.agg==="mean"?"Moyenne · ":"Somme · ")+heading(d.measure);

export default function Builder({file,headerRow}:{file:File;headerRow?:number}){
  const [proposal,setProposal]=useState<Proposal>();
  const [draft,setDraft]=useState<Draft[]>([]);
  const [title,setTitle]=useState("");
  const [about,setAbout]=useState("");
  const [tabs,setTabs]=useState<Tab[]>(TABS);
  const [step,setStep]=useState(0);
  const [active,setActive]=useState(-1);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [approved,setApproved]=useState(false);
  const [result,setResult]=useState("");
  const top=useRef<HTMLDivElement>(null);
  const started=useRef(false);
  const prepare=useCallback(async()=>{
    setError("");setBusy(true);
    try{
      const p=await upload<Proposal>("/api/apps/generate",file,headerRow,{},120000);
      const demo=file.name===DEMO_FILE;
      setTitle(demo?DEMO_TITLE:p.title);setAbout(demo?DEMO_ABOUT:p.about);
      setDraft(p.modules.map((m,i)=>({sheet:m.sheet,title:m.title||heading(m.sheet),grain:m.grain,fields:m.fields.map(f=>f.name),
        enabled:m.useful??i===0,measure:m.measure,group:m.group,agg:m.agg??(m.measure?"mean":"count"),editable:false,
        ...(demo&&DEMO_MODULES[m.sheet]?{title:m.sheet,enabled:true,...DEMO_MODULES[m.sheet]}:{})})));
      setProposal(p);
    }catch(e){setError((e as Error).message)}finally{setBusy(false)}
  },[file,headerRow]);
  useEffect(()=>{
    if(started.current)return;
    started.current=true;
    void prepare();
  },[prepare]);
  const chosen=draft.filter(m=>m.enabled);
  async function create(){
    setError("");setBusy(true);
    try{
      const modules=chosen.map(m=>({sheet:m.sheet,title:m.title.trim(),fields:m.fields,
        measure:m.agg==="count"?"":m.measure,group:m.group,agg:m.agg,editable:m.editable}));
      const a=await upload<{key:string}>("/api/apps/generate",file,headerRow,
        {blueprint:JSON.stringify({title:title.trim(),about:about.trim(),modules,tabs,approved})},120000);
      setResult("#/app/"+a.key);
    }catch(e){setError((e as Error).message)}finally{setBusy(false)}
  }
  function go(next:number){
    setStep(next);
    top.current?.scrollIntoView({block:"start"});
  }
  function patch(i:number,changes:Partial<Draft>){
    setApproved(false);
    const m={...draft[i],...changes};
    if(!m.fields.includes(m.group))m.group="";
    if(!m.fields.includes(m.measure)){m.measure="";m.agg="count"}
    setDraft(draft.map((d,j)=>i===j?m:d));
  }

  if(result)return <div className="ui-card bd-ok"><Check/><h2>« {title.trim()} » est prête</h2>
    <p className="ui-soft">Elle est enregistrée dans ton compte. Retrouve-la à tout moment dans « Mes applications ».</p>
    <a className="ui-btn primary" href={result} target="_blank" rel="noopener noreferrer">Ouvrir l’application <ArrowRight size={17}/></a>
    <button className="ui-btn plain" onClick={()=>{setResult("");setApproved(false);setStep(0)}}>Créer une autre version</button></div>;
  if(!proposal)return <div className="ui-card bd-ok" role={busy?"status":undefined}>
    {busy?<><LoaderCircle className="animate-spin"/><h2>Je prépare une proposition</h2><p className="ui-soft">Je lis tes feuilles pour choisir les modules, les champs et les indicateurs utiles. Tu pourras tout modifier.</p></>:
    <><p role="alert" className="ui-alert">{error}</p><button className="ui-btn primary" onClick={()=>void prepare()}>Réessayer</button></>}</div>;

  const sourceOf=(d:Draft)=>proposal.modules.find(m=>m.sheet===d.sheet)!;
  // A rule can be recalculated only when its input is kept, numeric and not itself a formula.
  const live=(d:Draft,rule:Module["fields"][number]["rule"])=>!!rule&&d.fields.includes(rule.input)&&sourceOf(d).fields.some(a=>a.name===rule.input&&!a.formula&&a.kind==="number");
  const frozen=chosen.filter(d=>d.editable&&sourceOf(d).fields.some(f=>f.formula&&d.fields.includes(f.name)&&!live(d,f.rule)));
  const kept=(sheet:string,field:string)=>chosen.some(d=>d.sheet===sheet&&d.fields.includes(field));
  const links=proposal.links.filter(l=>kept(l.sheet,l.key)&&kept(l.parent,l.target));
  const unnamed=proposal.links.filter(l=>l.name&&kept(l.sheet,l.key)&&!(kept(l.parent,l.target)&&kept(l.parent,l.name)));
  // What still blocks each step, told next to the button.
  const blocks=[!title.trim()?"Donne un nom à l’application.":"",
    !chosen.length?"Choisis au moins une feuille.":chosen.length>10?"Garde dix feuilles au maximum.":
    chosen.some(d=>!d.title.trim())?"Donne un nom à chaque module.":chosen.some(d=>!d.fields.length)?"Garde au moins un champ par module.":
    chosen.some(d=>d.agg!=="count"&&!d.measure)?"Choisis la mesure de chaque indicateur.":
    frozen.length?"Calculs figés dans "+frozen.map(d=>d.title).join(", ")+". Retire ces champs ou désactive les modifications.":"",
    approved?"":"Coche la confirmation pour créer l’application."];
  const reachable=blocks.findIndex(Boolean);
  const locked=(i:number)=>reachable>=0&&i>reachable;
  return <div className="bd" ref={top} style={{scrollMarginTop:90}}>
    <fieldset disabled={busy} className="ui-card">
      <nav className="bd-steps" aria-label="Étapes de création">{STEPS.map((name,i)=><button key={name} type="button" disabled={locked(i)} aria-current={i===step?"step":undefined} className={i<step?"done":""} onClick={()=>go(i)}>{i+1}. {name}</button>)}</nav>
      {step===0&&<div className="ui-stack">
        <label className="ui-field">Nom de l’application<input className="ui-input" maxLength={120} value={title} onChange={e=>{setTitle(e.target.value);setApproved(false)}}/></label>
        <label className="ui-field">À quoi elle sert<textarea className="ui-input" rows={3} maxLength={700} placeholder="Quelques mots affichés sur la page d’accueil" value={about} onChange={e=>{setAbout(e.target.value);setApproved(false)}}/></label>
        <h3>Onglets</h3>
        <div className="bd-tabs">
          <div className="bd-tab always"><LayoutDashboard size={19}/><b>Accueil</b><span className="ui-soft">Inclus</span><small>Indicateurs, graphiques et dernières fiches</small></div>
          {CHOICES.map(({id,name,text,Icon})=><label key={id} className="bd-tab"><Icon size={19}/><b>{name}</b>
            <input type="checkbox" checked={tabs.includes(id)} onChange={e=>{setApproved(false);setTabs(TABS.filter(t=>t===id?e.target.checked:tabs.includes(t)))}}/><small>{text}</small></label>)}
        </div>
        <p className="ui-soft">Tu pourras changer le nom et les onglets plus tard, dans les réglages de l’application.</p>
      </div>}
      {step===1&&<div className="ui-stack">
        <p className="ui-soft">Coche les feuilles à garder. Chacune devient un module. Ouvre-la pour régler ses champs et son indicateur.</p>
        {draft.map((d,i)=>{
          const source=sourceOf(d),opened=active===i;
          const formulas=source.fields.filter(f=>f.formula&&d.fields.includes(f.name));
          return <section key={d.sheet} className={"bd-mod"+(d.enabled?" on":"")}>
            <header><input type="checkbox" aria-label={"Garder la feuille "+d.sheet} checked={d.enabled} onChange={e=>patch(i,{enabled:e.target.checked})}/>
              <button type="button" aria-expanded={opened} onClick={()=>setActive(opened?-1:i)}><span className="min-w-0"><b>{d.title||d.sheet}</b>
                <span className="ui-soft">{format(source.rows)} lignes · {d.fields.length} champs{d.enabled&&metric(d)?" · "+metric(d):""}</span></span><ChevronDown size={18}/></button></header>
            {opened&&<div className="ui-stack">
              {(source.role||d.grain)&&<p className="ui-soft">{source.role||d.grain}</p>}
              <label className="ui-field">Nom du module<input className="ui-input" maxLength={72} value={d.title} onChange={e=>patch(i,{title:e.target.value})}/></label>
              <div className="ui-row between"><h3>Champs · {d.fields.length} sur {source.fields.length}</h3>
                <button type="button" className="ui-btn plain" onClick={()=>patch(i,{fields:source.fields.map(f=>f.name)})}>Tout garder</button></div>
              <div className="bd-chips">{source.fields.map(f=><label key={f.name} title={f.meaning||f.name}><input type="checkbox" checked={d.fields.includes(f.name)}
                onChange={e=>patch(i,{fields:source.fields.filter(x=>x.name===f.name?e.target.checked:d.fields.includes(x.name)).map(x=>x.name)})}/>
                {heading(f.name)}{f.key&&<LockKeyhole size={13} aria-label="clé"/>}{f.formula&&(live(d,f.rule)?" · règle":" · figé")}</label>)}</div>
              <div className="bd-opts">
                <label className="ui-field">Indicateur principal<select className="ui-input" value={d.agg} onChange={e=>patch(i,{agg:e.target.value as Module["agg"]})}>
                  <option value="count">Nombre de fiches</option><option value="sum">Somme</option><option value="mean">Moyenne</option></select></label>
                {d.agg!=="count"&&<label className="ui-field">Mesure<select className="ui-input" value={d.measure} onChange={e=>patch(i,{measure:e.target.value})}>
                  <option value="">Choisir…</option>{source.fields.filter(f=>f.role==="mesure"&&d.fields.includes(f.name)).map(f=><option key={f.name} value={f.name}>{heading(f.name)}</option>)}</select></label>}
                <label className="ui-field">Regrouper par<select className="ui-input" value={d.group} onChange={e=>patch(i,{group:e.target.value})}><option value="">Sans regroupement</option>
                  {source.fields.filter(f=>d.fields.includes(f.name)&&f.distinct<=100).map(f=><option key={f.name} value={f.name}>{heading(f.name)}</option>)}</select></label>
              </div>
              <label className="ui-check"><input type="checkbox" checked={d.editable} onChange={e=>patch(i,{editable:e.target.checked})}/><span><b>Autoriser les modifications</b><br/><span className="ui-soft">Ajouter, modifier et supprimer des fiches dans l’application</span></span></label>
              {formulas.map(f=><p className="ui-soft" key={f.name}>{heading(f.name)} · {live(d,f.rule)?
                "Règle recalculée sur "+f.rule!.input+" "+f.rule!.operator+" "+f.rule!.current_threshold:"Valeurs figées, lecture seule requise"}{f.replacements>0&&" · "+f.replacements+" valeurs de remplacement ignorées"}</p>)}
              {!!source.unresolved&&<p className="ui-soft">{source.unresolved} formules non résolues dans cette feuille. Les résultats indisponibles seront vides.</p>}
            </div>}
          </section>})}
      </div>}
      {step===2&&<div className="ui-stack">
        <div><h2>{title}</h2>{about&&<p className="ui-soft">{about}</p>}</div>
        <p>Onglets · {["Accueil",...CHOICES.filter(c=>tabs.includes(c.id)).map(c=>c.name),"Réglages"].join(", ")}</p>
        <div className="bd-sum">{chosen.map(d=><div key={d.sheet}><div className="ui-row between"><b>{d.title}</b><span className={"ui-badge"+(d.editable?"":" warm")}>{d.editable?"Modifiable":"Lecture seule"}</span></div>
          <p className="ui-soft">{metric(d)||"Nombre de fiches"}{d.group&&" par "+heading(d.group)} · {d.fields.map(f=>heading(f)).join(", ")}</p></div>)}</div>
        {!!links.length&&<details className="ui-soft"><summary>{links.length} lien(s) conservé(s) entre les modules</summary>{links.map(l=><p key={l.label}>{l.label}</p>)}</details>}
        {unnamed.map(l=><p className="ui-soft" key={l.label}>{l.sheet} affichera les codes de {l.key}. Pour voir les noms à la place, garde aussi {l.target} et {l.name} dans la feuille {l.parent}.</p>)}
        <p className="ui-soft">Ton fichier Excel reste intact. Seul ton compte pourra ouvrir l’application.</p>
        <label className="ui-check"><input type="checkbox" checked={approved} onChange={e=>setApproved(e.target.checked)}/>J’ai vérifié les champs, les indicateurs, les règles et les accès.</label>
      </div>}
      {error&&<p role="alert" className="ui-alert" style={{marginTop:16}}>{error}</p>}
      {blocks[step]&&<p className="ui-soft" role="status" style={{marginTop:16}}>{blocks[step]}</p>}
      <div className="bd-foot">
        {step>0?<button type="button" className="ui-btn" onClick={()=>go(step-1)}><ArrowLeft size={17}/> Retour</button>:<span/>}
        {step<2?<button type="button" className="ui-btn primary" disabled={!!blocks[step]} onClick={()=>go(step+1)}>Continuer <ArrowRight size={17}/></button>:
          <button type="button" className="ui-btn primary" disabled={blocks.some(Boolean)||busy} onClick={()=>void create()}>{busy?<><LoaderCircle size={17} className="animate-spin"/> Création…</>:"Créer l’application"}</button>}
      </div>
    </fieldset>
    <aside><h3>Aperçu</h3>
      <AppPreview title={title} tabs={tabs} modules={chosen.map(d=>({title:d.title,count:d.title,metric:metric(d),editable:d.editable}))}/>
      <p className="ui-soft">Les vrais chiffres apparaîtront une fois l’application créée.</p></aside>
  </div>;
}
