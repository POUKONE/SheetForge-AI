import {useEffect,useState} from "react";
import {Printer,Sparkles,ArrowRight} from "lucide-react";
import {call,format as f,heading,type Module,type Names} from "./model";
import {modelLabel,privacyNotice,useAI} from "../hooks/useAI";
import "./analytics.css";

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
type Props={m:Module;names?:Names;appKey:string;index:number;version:number;q:string;category:string;categoryName:string;ask:()=>void};
const pct=(v:N)=>v===null?"—":f(v)+" %";
const sign=(v:N)=>v!==null&&v>0?"+"+f(v):f(v);

function ChangeTable({a,group}:{a:Study;group:string}){
  const c=a.comparison;
  if(!c)return <p>La comparaison nécessite deux mois distincts avec des dates reconnues. Les autres analyses restent disponibles.</p>;
  const t=c.total;
  return <>
    <div className="a63-change"><div>{a.start}<strong>{f(t.before)}</strong>{t.n1} fiches</div><ArrowRight/>
      <div>{a.end}<strong>{f(t.after)}</strong>{t.n2} fiches</div>
      <div>Écart net<strong>{sign(t.delta)}</strong>{pct(t.pct)}</div></div>
    {!!a.group&&<><div className="sf-table"><table><thead><tr>{[group,a.start,a.end,"Écart","Variation","Part de l’écart"].map((k,i)=><th key={i}>{k}</th>)}</tr></thead>
      <tbody>{c.items.map((row,i)=><tr key={i}><td title={row.name}>{row.name}</td>
        <td>{f(row.before)}{!row.n1?" *":""}</td><td>{f(row.after)}{!row.n2?" *":""}</td>
        <td>{sign(row.delta)}</td><td>{pct(row.pct)}</td><td>{pct(row.share)}</td></tr>)}</tbody></table></div>
      <p>{c.items.length} groupes sur {c.size}, par écart absolu. * Groupe absent, compté à zéro pour les sommes et les effectifs. Les moyennes ne sont pas additives.</p>
      <p>Part = écart du groupe / écart net. Les compensations peuvent donner des parts négatives ou supérieures à 100 %. Parts masquées si l’écart est nul ou les mesures incomplètes.</p></>}
    <p>{a.missingDates} dates absentes ou invalides exclues de la comparaison. Les périodes peuvent être incomplètes. Le taux de variation exige un départ positif.</p>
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
    return <label>{label}<select value={value} onChange={e=>change(e.target.value)}>
      {empty&&<option value="">{empty}</option>}{list.map(x=><option key={x} value={x}>{title(x)}</option>)}</select></label>
  }
  const months=report?.value.months??[];
  const from=start||months.at(-2)||"",to=end||months.at(-1)||"";
  const ceiling=Math.max(...(a?.groups??[]).map(g=>Math.abs(g.value??0)))||1;
  return <section className="a63">
    <fieldset disabled={pending} className="sf-dark a63-tools">
      {numbers.length>0&&select("Mesure",numbers,measure,v=>{setMeasure(v);setDraft("");setThreshold("");if(v===other)setOther(measure)})}
      <label>Calcul<select value={agg} onChange={e=>setAgg(e.target.value)}><option value="count">Nombre de fiches</option>
        {!!measure&&<><option value="sum">Somme</option><option value="mean">Moyenne</option></>}</select></label>
      {select("Ventiler par",m.fields.map(x=>x.name),group,setGroup,"Ensemble")}
      {dates.length>0&&select("Date",dates,date,v=>{setDate(v);setStart("");setEnd("");setReport(undefined)})}
      {months.length>1&&<>
        {select("Départ",months.slice(0,-1),from,v=>{setStart(v);if(v>=to)setEnd(months[months.length-1])})}
        {select("Arrivée",months.slice(1),to,v=>{setEnd(v);if(v<=from)setStart(months[0])})}
      </>}
      {numbers.length>1&&select("Corréler avec",numbers.filter(x=>x!==measure),other,setOther,"Aucune")}
    </fieldset>
    {error?<p role="alert">{error}</p>:!a?<p role="status">Analyse des fiches en cours…</p>:!a.n?<p>Aucun résultat. Modifie la recherche ou le filtre.</p>:<>
      <section className="sf-dark a63-summary"><div className="sf-row"><h3>Constats vérifiables</h3>
        <button onClick={()=>window.print()}><Printer size={16}/> Imprimer / PDF</button></div>
        <p>{m.sheet} · {a.n} fiches · {category?title(m.group)+" = "+categoryName:"Toutes catégories"}{q&&" · Recherche "+q}. Les mois sélectionnés concernent uniquement la comparaison. Les autres résultats couvrent toutes les périodes filtrées.</p>
        <ul>{a.facts.map((s,i)=><li key={i}>{s}</li>)}</ul>
        <div className="sf-tabs"><button className="primary" disabled={pending} onClick={explain}><Sparkles size={16}/>{pending?"Lecture en cours…":"Expliquer avec "+(server?.name??"l’IA")}</button>
        <button onClick={ask}>Ouvrir le chat</button></div>
        {server?.hosted&&<p>{privacyNotice(server)}</p>}
        {aiError&&<p role="alert">{aiError}</p>}
        {ai&&<div className="a63-focus">{ai.text?<><b>Ce qu’il faut retenir</b>{ai.text.split(/\n+/).map((s,i)=><p key={i}>{s}</p>)}</>:ai.selected?<><b>Lecture prioritaire · {modelLabel(ai.usage.model)}</b>
          {ai.selected.facts.map((s,i)=><p key={i}>{s}</p>)}<b>{ai.selected.question}</b></>:<p>{ai.notice} Les constats calculés restent disponibles.</p>}
          {ai.usage.api_calls>0&&<p>Avec l’aide de {modelLabel(ai.usage.model)}</p>}</div>}
      </section>
      {!!date&&<article className="sf-dark"><h3>Comparaison · {a.label}</h3><ChangeTable a={a} group={title(group)}/></article>}
      <div className="a63-grid">
      {!!group&&<article className="sf-dark"><h3>{a.label} par {title(group)}</h3>
        <p>{a.groups.length} groupes sur {a.groupCount} · triés par effectif</p>
        {a.groups.map((g,i)=><div className="a63-bar" key={i}><div>{g.name} · {f(g.n)} fiches<b>{f(g.value)}</b></div>
          <div><i style={{width:100*Math.abs(g.value??0)/ceiling+"%",background:(g.value??0)<0?"#ffa022":"#baff62"}}/></div></div>)}
        <p>Longueur proportionnelle à la valeur absolue.</p></article>}
      {measure&&<article className="sf-dark"><h3>Distribution · {title(measure)}</h3>
        <p>{a.used} valeurs numériques sur {a.n} fiches · {a.n-a.used} exclues</p>
        {a.stats&&<div className="a63-stat">{[["Minimum",a.stats.min],["Médiane",a.stats.median],["Moyenne",a.stats.mean],["Maximum",a.stats.max]].map(([k,v])=><div key={k}>{k}<strong>{f(Number(v))}</strong></div>)}</div>}
        <h3>Valeurs atypiques</h3>{a.bounds?<><p>{a.flagCount} hors de l’intervalle [{f(a.bounds[0])} à {f(a.bounds[1])}]. Bornes calculées avec 1,5 fois l’écart interquartile. À vérifier avant correction.</p>
        {a.flags.map(v=><p key={v.id}>Fiche #{v.id} · {v.source?"ligne Excel "+v.source:"ajoutée dans l’application"} · {f(v.value)}</p>)}</>:<p>Détection suspendue. Il faut au moins 8 valeurs et un écart interquartile positif.</p>}
      </article>}
      {other&&<article className="sf-dark"><h3>Corrélation · {title(measure)} × {title(other)}</h3>
        <p>{a.pairs} paires complètes</p>{a.coefficient===null?<p>Corrélation non affichée. Il faut au moins 8 paires et deux séries non constantes.</p>:<><strong>Pearson · {a.coefficient.toLocaleString("fr-FR",{maximumFractionDigits:4})}</strong><p>Proche de 1, les variables évoluent dans le même sens. Proche de −1, elles évoluent en sens inverse. Une corrélation ne prouve aucune cause.</p></>}</article>}
      {measure&&<article className="sf-dark"><h3>Simulation · {title(measure)}</h3>
        <label>Compter les valeurs strictement supérieures à<input disabled={pending} type="number" step="any" placeholder="Saisir un seuil" value={draft} onChange={e=>setDraft(e.target.value)}/></label><button disabled={pending||!draft||draft===threshold} onClick={()=>setThreshold(draft)}>Simuler</button> 
        {a.scenario&&<strong>{f(a.scenario.above)} sur {f(a.scenario.total)} valeurs au-dessus de {f(a.scenario.threshold)}</strong>}
        <p>Scénario en lecture seule. Les règles et les fiches restent intactes.</p></article>}
      </div>
      <article className="sf-dark"><h3>Questions à vérifier</h3>{a.questions.map(s=><p key={s}>{s}</p>)}<hr/>
      <p>Calcul · {a.label} · Groupe · {group?title(group):"Ensemble"} · Date · {date?title(date):"Aucune"}</p><p>Source · {m.sheet} · {m.grain}</p><p>Calculs effectués sur toutes les fiches sélectionnées. Les valeurs absentes sont ignorées pour les mesures. Les effectifs comptent les lignes. Les 10 valeurs atypiques les plus éloignées de la médiane sont affichées au maximum.</p></article>
    </>}
  </section>
}
