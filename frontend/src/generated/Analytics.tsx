import {useEffect,useState} from "react";
import {Printer,Sparkles,ArrowRight} from "lucide-react";
import {Bars} from "./charts";
import {call,format as f,heading,type Module,type Names} from "./model";
import {modelLabel,privacyNotice,useAI} from "../hooks/useAI";

type N=number|null;
type Delta={name:string;before:N;after:N;delta:N;pct:N;share:N;n1:number;n2:number};
type Study={
  label:string;group:string;date:string;measure:string;other:string;overall:N;n:number;used:number;
  facts:string[];questions:string[];months:string[];start:string;end:string;missingDates:number;
  stats:null|{min:number;max:number;mean:number;median:number};
  comparison:null|{total:Delta;items:Delta[];size:number;complete:boolean};
  groups:{name:string;n:number;value:N}[];groupCount:number;
  flags:{id:number;source:N;value:number}[];flagCount:number;bounds:number[]|null;
  coefficient:N;pairs:number;scenario:null|{above:number;total:number;threshold:number};
};
type Reading={text?:string|null;notice?:string|null;selected:null|{facts:string[];question:string};usage:{api_calls:number;total_tokens:N;model:string}};
type Props={m:Module;names?:Names;appKey:string;index:number;version:number;q:string;category:string;categoryName:string;ask?:()=>void};
const PANES=["Synthèse","Évolution","Répartition","Valeurs","Simulation"];
const pct=(v:N)=>v===null?"—":f(v)+" %";
const sign=(v:N)=>v!==null&&v>0?"+"+f(v):f(v);

function ChangeTable({a,group}:{a:Study;group:string}){
  const c=a.comparison;
  if(!c)return <p>La comparaison nécessite deux mois distincts avec des dates reconnues. Les autres analyses restent disponibles.</p>;
  const t=c.total;
  return <>
    <div className="an-change"><div>{a.start}<strong>{f(t.before)}</strong>{t.n1} fiches</div><ArrowRight size={20}/>
      <div>{a.end}<strong>{f(t.after)}</strong>{t.n2} fiches</div>
      <div>Écart net<strong>{sign(t.delta)}</strong>{pct(t.pct)}</div></div>
    {!!a.group&&<><div className="ui-table"><table><thead><tr>{[group,a.start,a.end,"Écart","Variation","Part de l’écart"].map((k,i)=><th className={i?"num":""} key={i}>{k}</th>)}</tr></thead>
      <tbody>{c.items.map((row,i)=><tr key={i}><td title={row.name}>{row.name}</td>
        <td className="num">{f(row.before)}{!row.n1?" *":""}</td><td className="num">{f(row.after)}{!row.n2?" *":""}</td>
        <td className="num">{sign(row.delta)}</td><td className="num">{pct(row.pct)}</td><td className="num">{pct(row.share)}</td></tr>)}</tbody></table></div>
      <details className="ui-soft"><summary>Comment lire ce tableau</summary><p>{c.items.length} groupes sur {c.size}, par écart absolu. * Groupe absent, compté à zéro pour les sommes et les effectifs. Les moyennes ne sont pas additives.</p>
      <p>Part = écart du groupe / écart net. Les compensations peuvent donner des parts négatives ou supérieures à 100 %. Parts masquées si l’écart est nul ou les mesures incomplètes.</p></details></>}
    <p className="ui-soft">{a.missingDates} dates absentes ou invalides exclues de la comparaison. Les périodes peuvent être incomplètes. Le taux de variation exige un départ positif.</p>
  </>;
}

export default function Analytics({m,names,index,appKey,version,q,category,categoryName,ask}:Props){
  const server=useAI();
  const title=(field:string)=>heading(field,names,m.fields);
  const numbers=m.fields.filter(x=>x.role==="mesure").map(x=>x.name);
  const dates=m.fields.filter(x=>x.kind==="date").map(x=>x.name);
  const dimensions=m.fields.filter(x=>x.role!=="mesure"&&x.kind!=="date").map(x=>x.name);
  const [measure,setMeasure]=useState(m.measure||numbers[0]||"");
  const [agg,setAgg]=useState<string>(m.agg);
  const [other,setOther]=useState(numbers.find(x=>x!==measure)||"");
  const [group,setGroup]=useState(m.fields.find(x=>x.role==="référence")?.name||m.group||dimensions[0]||"");
  const [date,setDate]=useState(dates[0]||"");
  const [start,setStart]=useState("");
  const [end,setEnd]=useState("");
  const [draft,setDraft]=useState("");
  const [threshold,setThreshold]=useState("");
  const [report,setReport]=useState<{key:string;value:Study}>();
  const [error,setError]=useState("");
  const [ai,setAI]=useState<Reading>();
  const [pending,setPending]=useState(false);
  const [pane,setPane]=useState(0);
  const [aiError,setAIError]=useState("");
  const key=JSON.stringify({index,version,measure,agg,other,group,date,start,end,q,category,threshold:threshold===""?null:Number(threshold)});
  const a=report?.key===key?report.value:undefined;
  useEffect(()=>{
    let live=true;
    setError("");setAI(undefined);setAIError("");
    const id=setTimeout(()=>{call<Study>(appKey,"explore","POST",JSON.parse(key))
      .then(value=>{if(live)setReport({key,value})}).catch(e=>{if(live)setError(e.message)})},220);
    return ()=>{live=false;clearTimeout(id)};
  },[key,appKey]);
  async function explain(){
    setPending(true);setAIError("");setAI(undefined);
    try{setAI(await call<Reading>(appKey,"explore","POST",{...JSON.parse(key),explain:true}))}
    catch(e){setAIError((e as Error).message)}finally{setPending(false)}
  }
  function select(label:string,list:string[],value:string,change:(v:string)=>void,empty=""){
    return <label className="ui-field">{label}<select className="ui-input" value={value} onChange={e=>change(e.target.value)}>
      {empty&&<option value="">{empty}</option>}{list.map(x=><option key={x} value={x}>{title(x)}</option>)}</select></label>
  }
  const months=report?.value.months??[];
  const from=start||months.at(-2)||"",to=end||months.at(-1)||"";
  const panes=PANES.map((name,i)=>({name,i})).filter(({i})=>(i!==1||dates.length>0)&&(i!==2||!!group)&&(i<3||!!measure));
  const shown=panes.some(p=>p.i===pane)?pane:0;
  return <section className="an">
    <fieldset disabled={pending} className="ui-card an-tools">
      {numbers.length>0&&select("Mesure",numbers,measure,v=>{setMeasure(v);setDraft("");setThreshold("");if(v===other)setOther(measure)})}
      <label className="ui-field">Calcul<select className="ui-input" value={agg} onChange={e=>setAgg(e.target.value)}><option value="count">Nombre de fiches</option>
        {!!measure&&<><option value="sum">Somme</option><option value="mean">Moyenne</option></>}</select></label>
      {select("Regrouper par",m.fields.map(x=>x.name),group,setGroup,"Ensemble")}
      {dates.length>1&&select("Date",dates,date,v=>{setDate(v);setStart("");setEnd("");setReport(undefined)})}
      {months.length>1&&<>
        {select("Départ",months.slice(0,-1),from,v=>{setStart(v);if(v>=to)setEnd(months[months.length-1])})}
        {select("Arrivée",months.slice(1),to,v=>{setEnd(v);if(v<=from)setStart(months[0])})}
      </>}
      {numbers.length>1&&select("Corréler avec",numbers.filter(x=>x!==measure),other,setOther,"Aucune")}
    </fieldset>
    <div className="ui-tabs" role="tablist" aria-label="Analyses">{panes.map(({name,i})=><button key={name} role="tab" aria-selected={shown===i} onClick={()=>setPane(i)}>{name}</button>)}</div>
    {error?<p role="alert" className="ui-alert">{error}</p>:!a?<p role="status" className="ui-soft">Analyse des fiches en cours…</p>:!a.n?<p>Aucun résultat. Modifie la recherche ou le filtre.</p>:<>
      <div className={"an-pane"+(shown===0?"":" off")}>
        <section className="ui-card wide"><div className="ui-row between"><h2>Constats vérifiables</h2>
          <button className="ui-btn" onClick={()=>window.print()}><Printer size={16}/> Imprimer / PDF</button></div>
          <ul>{a.facts.map((s,i)=><li key={i}>{s}</li>)}</ul>
          <div className="ui-row"><button className="ui-btn primary" disabled={pending} onClick={explain}><Sparkles size={16}/>{pending?"Lecture en cours…":"Expliquer avec "+(server?.name??"l’IA")}</button>
            {ask&&<button className="ui-btn" onClick={ask}>Poser une question</button>}</div>
          {aiError&&<p role="alert" className="ui-alert" style={{marginTop:14}}>{aiError}</p>}
          {ai&&<div className="an-read">{ai.text?<><b>Ce qu’il faut retenir</b>{ai.text.split(/\n+/).map((s,i)=><p key={i}>{s}</p>)}</>:ai.selected?<><b>Lecture prioritaire · {modelLabel(ai.usage.model)}</b>
            {ai.selected.facts.map((s,i)=><p key={i}>{s}</p>)}<b>{ai.selected.question}</b></>:<p>{ai.notice} Les constats calculés restent disponibles.</p>}
            {ai.usage.api_calls>0&&<p className="ui-soft">Avec l’aide de {modelLabel(ai.usage.model)}</p>}</div>}
          {server?.hosted&&<p className="ui-soft" style={{marginTop:14}}>{privacyNotice(server)}</p>}
        </section>
        <section className="ui-card"><h2>Questions à vérifier</h2><ul>{a.questions.map(s=><li key={s}>{s}</li>)}</ul></section>
        <section className="ui-card"><h2>Périmètre</h2><p className="ui-soft">{m.title} · {f(a.n)} fiches · {category?title(m.group)+" = "+categoryName:"toutes catégories"}{q&&" · recherche "+q}. Les mois choisis concernent uniquement la comparaison. Les autres résultats couvrent toutes les périodes.</p>
          <p className="ui-soft">Les valeurs absentes sont ignorées pour les mesures. {m.grain}</p></section>
      </div>
      {!!date&&<div className={"an-pane"+(shown===1?"":" off")}><section className="ui-card wide"><h2>Comparaison · {a.label}</h2><ChangeTable a={a} group={title(group)}/></section></div>}
      {!!group&&<div className={"an-pane"+(shown===2?"":" off")}><section className="ui-card wide"><h2>{a.label} par {title(group)}</h2>
        <p className="ui-soft">{a.groups.length} groupes sur {a.groupCount}, triés par nombre de fiches</p>
        <Bars items={a.groups.map(g=>({name:g.name,value:g.value,note:f(g.n)+" fiches"}))}/></section></div>}
      {measure&&<div className={"an-pane"+(shown===3?"":" off")}>
        <section className="ui-card"><h2>Distribution · {title(measure)}</h2>
          <p className="ui-soft">{f(a.used)} valeurs sur {f(a.n)} fiches · {f(a.n-a.used)} exclues</p>
          {a.stats&&<div className="an-stat">{[["Minimum",a.stats.min],["Médiane",a.stats.median],["Moyenne",a.stats.mean],["Maximum",a.stats.max]].map(([k,v])=><div key={k}>{k}<strong>{f(Number(v))}</strong></div>)}</div>}</section>
        <section className="ui-card"><h2>Valeurs atypiques</h2>{a.bounds?<><p className="ui-soft">{a.flagCount} hors de l’intervalle {f(a.bounds[0])} à {f(a.bounds[1])}. Bornes calculées avec 1,5 fois l’écart interquartile. À vérifier avant correction, dix affichées au maximum.</p>
          <ul>{a.flags.map(v=><li key={v.id}>{f(v.value)} · fiche #{v.id}{v.source?" · ligne Excel "+v.source:" · ajoutée dans l’application"}</li>)}</ul></>:<p className="ui-soft">Détection suspendue. Il faut au moins 8 valeurs et un écart interquartile positif.</p>}</section>
        {other&&<section className="ui-card"><h2>Corrélation · {title(measure)} et {title(other)}</h2>
          <p className="ui-soft">{f(a.pairs)} paires complètes</p>{a.coefficient===null?<p>Corrélation non affichée. Il faut au moins 8 paires et deux séries non constantes.</p>:<div className="an-stat"><div>Pearson<strong>{a.coefficient.toLocaleString("fr-FR",{maximumFractionDigits:4})}</strong></div><p>Proche de 1, les variables évoluent dans le même sens. Proche de −1, elles évoluent en sens inverse. Une corrélation ne prouve aucune cause.</p></div>}</section>}
      </div>}
      {measure&&<div className={"an-pane"+(shown===4?"":" off")}><section className="ui-card wide"><h2>Simulation · {title(measure)}</h2>
        <p className="ui-soft">Teste un seuil. Les règles et les fiches restent intactes.</p>
        <form className="ui-row" style={{alignItems:"flex-end"}} onSubmit={e=>{e.preventDefault();setThreshold(draft)}}><label className="ui-field">Compter les valeurs supérieures à<input className="ui-input" disabled={pending} type="number" step="any" placeholder="Saisir un seuil" value={draft} onChange={e=>setDraft(e.target.value)}/></label>
          <button className="ui-btn primary" disabled={pending||!draft||draft===threshold}>Simuler</button></form>
        {a.scenario&&<div className="an-stat" style={{marginTop:18}}><div>Au-dessus de {f(a.scenario.threshold)}<strong>{f(a.scenario.above)} sur {f(a.scenario.total)}</strong></div></div>}</section></div>}
    </>}
  </section>
}
