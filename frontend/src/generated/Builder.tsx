import {useState} from "react";
import {ArrowRight,Check,Layers,LockKeyhole} from "lucide-react";
import {upload} from "../services/api";
import type {Module,Proposal} from "./model";
import "./studio.css";

type Draft=Omit<Module,"fields">&{fields:string[];enabled:boolean};
export default function Builder({file,headerRow}:{file:File;headerRow?:number}){
  const [proposal,setProposal]=useState<Proposal>();
  const [draft,setDraft]=useState<Draft[]>([]);
  const [title,setTitle]=useState("");
  const [about,setAbout]=useState("");
  const [active,setActive]=useState(0);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [approved,setApproved]=useState(false);
  const [result,setResult]=useState("");
  async function run(create:boolean){
    setError("");setBusy(true);
    try{
      if(!create){
        const p=await upload<Proposal>("/api/apps/generate",file,headerRow,{},120000);
        setTitle(p.title);setAbout(p.about);setActive(0);setApproved(false);setResult("");
        setDraft(p.modules.map((m,i)=>({sheet:m.sheet,title:m.title||m.sheet,grain:m.grain,fields:m.fields.map(f=>f.name),
          enabled:m.useful??i===0,measure:m.measure,group:m.group,agg:m.agg??(m.measure?"mean":"count"),editable:false})));
        setProposal(p);
      }else if(approved){
        const modules=draft.filter(m=>m.enabled).map(m=>({sheet:m.sheet,title:m.title.trim(),fields:m.fields,
          measure:m.agg==="count"?"":m.measure,group:m.group,agg:m.agg,editable:m.editable}));
        const a=await upload<{key:string}>("/api/apps/generate",file,headerRow,
          {blueprint:JSON.stringify({title:title.trim(),about:about.trim(),modules,approved})},120000);
        setResult("#/app/"+a.key);
      }
    }catch(e){setError((e as Error).message)}finally{setBusy(false)}
  }
  const current=draft[active],source=proposal?.modules[active];
  function patch(changes:Partial<Draft>){
    setApproved(false);
    const m={...current,...changes};
    if(!m.fields.includes(m.group))m.group="";
    if(!m.fields.includes(m.measure)){m.measure="";m.agg="count"}
    setDraft(draft.map((d,i)=>i===active?m:d));
  }
  const chosen=draft.filter(m=>m.enabled);
  const frozen=chosen.filter(d=>d.editable&&proposal?.modules.find(m=>m.sheet===d.sheet)?.fields.some(f=>f.formula&&d.fields.includes(f.name)&&
    (!f.rule||!d.fields.includes(f.rule.input)||!proposal.modules.find(m=>m.sheet===d.sheet)?.fields.some(a=>a.name===f.rule?.input&&!a.formula&&a.kind==="number"))));
  const invalid=!!frozen.length||chosen.some(d=>!d.fields.length||!d.title.trim()||(d.agg!=="count"&&!d.measure));
  const links=proposal?.links.filter(l=>chosen.some(d=>d.sheet===l.sheet&&d.fields.includes(l.key))&&chosen.some(d=>d.sheet===l.parent&&d.fields.includes(l.target)));
  const kept=(sheet:string,field:string)=>chosen.some(d=>d.sheet===sheet&&d.fields.includes(field));
  const unnamed=proposal?.links.filter(l=>l.name&&kept(l.sheet,l.key)&&!(kept(l.parent,l.target)&&kept(l.parent,l.name)));
  return <section className="sf6 sf-builder">
    <div className="sf-row"><div><small><Layers size={15}/> CRÉATION D’APPLICATION</small><h2>{result?"Application créée":proposal?"Vérifie ta configuration":"Du classeur à l’application"}</h2></div>
      {!proposal&&<button className="primary" disabled={busy} onClick={()=>run(false)}>Préparer mon application <ArrowRight size={16}/></button>}</div>
    {!proposal&&<p>Choisis les données, les indicateurs et les droits de modification avant la création.</p>}
    {error&&<p role="alert">{error}</p>}
    {busy&&<p role="status">Je prépare ton application…</p>}
    {result?<><p>Application enregistrée dans ton compte. Retrouve-la à tout moment dans « Mes applications ».</p>
      <a className="primary" href={result} target="_blank" rel="noopener noreferrer">Ouvrir {title} <ArrowRight size={16}/></a></>:
    proposal&&source&&current&&<fieldset disabled={busy}>
      <label>Nom de l’application<input maxLength={120} value={title} onChange={e=>{setTitle(e.target.value);setApproved(false)}}/></label>
      {proposal.about&&<label>À quoi elle sert<textarea rows={4} maxLength={700} value={about} onChange={e=>{setAbout(e.target.value);setApproved(false)}}/></label>}
      <div className="sf-tabs">{draft.map((m,i)=><button key={m.sheet} aria-pressed={i===active} onClick={()=>setActive(i)}>{m.enabled&&<Check size={14}/>}{m.sheet}</button>)}</div>
      <label className="inline"><input type="checkbox" checked={current.enabled} onChange={e=>patch({enabled:e.target.checked})}/>Inclure cette feuille · {source.rows} lignes</label>
      {source.role&&<p>{source.role}</p>}
      <p>{current.grain}</p>
      {current.enabled&&<>
      <label>Nom du module<input maxLength={72} value={current.title} onChange={e=>patch({title:e.target.value})}/></label>
      <h3>Champs à conserver</h3>
      <div className="sf-choices">{source.fields.map(f=><label key={f.name} className="inline" title={f.meaning||undefined}><input type="checkbox" checked={current.fields.includes(f.name)}
        onChange={e=>patch({fields:source.fields.filter(x=>x.name===f.name?e.target.checked:current.fields.includes(x.name)).map(x=>x.name)})}/>
        {f.name} {f.key&&<LockKeyhole size={13}/>} {f.formula&&(f.rule?" · règle":" · figé")}</label>)}</div>
      <div className="sf-options">
        <label>Indicateur à valider<select value={current.agg} onChange={e=>patch({agg:e.target.value as Module["agg"]})}>
          <option value="count">Nombre de lignes</option><option value="sum">Somme</option><option value="mean">Moyenne</option></select></label>
        {current.agg!=="count"&&<label>Mesure<select value={current.measure} onChange={e=>patch({measure:e.target.value})}>
          <option value="">Choisir…</option>{source.fields.filter(f=>f.role==="mesure"&&current.fields.includes(f.name)).map(f=><option key={f.name}>{f.name}</option>)}</select></label>}
        <label>Graphique par<select value={current.group} onChange={e=>patch({group:e.target.value})}><option value="">Sans graphique</option>
          {source.fields.filter(f=>current.fields.includes(f.name)&&f.distinct<=100).map(f=><option key={f.name}>{f.name}</option>)}</select></label>
      </div>
      <label className="inline"><input type="checkbox" checked={current.editable} onChange={e=>patch({editable:e.target.checked})}/>Autoriser la création, la modification et la suppression de fiches</label>
      {source.fields.filter(f=>f.formula&&current.fields.includes(f.name)).map(f=><p key={f.name}>{f.name} · {f.rule&&current.fields.includes(f.rule.input)&&!source.fields.find(x=>x.name===f.rule?.input)?.formula?
        "Règle recalculée sur "+f.rule.input+" "+f.rule.operator+" "+f.rule.current_threshold:"Valeurs figées, lecture seule requise"}{f.replacements>0&&" · "+f.replacements+" valeurs de remplacement ignorées"}</p>)}
      {!!source.unresolved&&<p>{source.unresolved} formules non résolues dans cette feuille. Les résultats indisponibles seront vides.</p>}
      </>}
      <hr/><h3>{chosen.length} module(s) retenu(s)</h3>
      {chosen.map(d=><p key={d.sheet}>{d.title} · {d.fields.length} champs · {d.agg==="count"?"Nombre de fiches":(d.agg==="mean"?"Moyenne de ":"Somme de ")+d.measure} · {d.editable?"modifiable":"lecture seule"}</p>)}
      {links?.map(l=><p key={l.label}>{l.label}</p>)}
      {unnamed?.map(l=><p key={l.label}>{l.sheet} affichera les codes de {l.key}. Pour voir les noms à la place, garde aussi {l.target} et {l.name} dans la feuille {l.parent}.</p>)}
      {!!frozen.length&&<p role="alert">Calculs figés dans {frozen.map(d=>d.sheet).join(", ")}. Retire ces champs ou désactive les modifications pour ces modules.</p>}
      <p>Seuls les liens entre les champs inclus seront conservés. Le fichier Excel reste intact. Seul ton compte pourra ouvrir l’application.</p>
      <label className="inline"><input type="checkbox" checked={approved} onChange={e=>setApproved(e.target.checked)}/>J’ai vérifié les champs, les indicateurs, les règles et les accès.</label>
      <div className="sf-row"><button onClick={()=>setProposal(undefined)}>Fermer</button>
      <button className="primary" onClick={()=>run(true)} disabled={!approved||!title.trim()||!chosen.length||invalid}>Créer l’application <ArrowRight size={16}/></button></div>
    </fieldset>}
  </section>;
}
