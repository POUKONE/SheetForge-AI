import {ChartNoAxesCombined, CircleDot, Sparkles, ArrowUpRight} from "lucide-react";
import {format,heading,type Module,type Listing} from "./model";

type Point={name:string;value:number|null};
export type Report=Listing & {dashboard:{
  matches:number|null;dimension:string;distinct:number|null;extra:string|null;average:number|null;
  periods:string[];date:string|null;series:Point[];skipped:number;
  distribution:{name:string;count:number}[];breakdown:{name:string;values:(number|null)[]}[];
}};
const colors=["#bcff65","#ff9f20","#fafafa","#95c9ff","#f9bed6","#b7aba2"];
const month=(s:string)=>s.slice(5)+"/"+s.slice(0,4);

function MiniLines({report}:{report:Report}){
  const {series,breakdown}=report.dashboard;
  const lines=breakdown.length?breakdown:[{values:series.map(p=>p.value)}];
  const vals=lines.flatMap(l=>l.values.map(n=>n??0));
  const top=Math.max(...vals,0),bottom=Math.min(...vals,0);
  if(series.length<2)return null;
  return <svg className="sf-lines" viewBox="0 0 220 58" preserveAspectRatio="none" aria-hidden="true">
    {lines.map((l,i)=><path key={i} stroke={colors[i]} strokeWidth="1.7" fill="none" d={l.values.map((v,j)=>v===null?"":(j===0||l.values[j-1]==null?"M":"L")+(j*220/(series.length-1))+" "+(52-45*(v-bottom)/(top-bottom||1))).join(" ")}/>)}
  </svg>
}

function PillChart({r,metric,group}:{r:Report;metric:string;group:string}){
  const {series,breakdown,skipped,date}=r.dashboard;
  const months=series.length>0;
  const points=months?series:r.bars;
  const lines=months&&breakdown.length?breakdown:[{name:metric,values:points.map(p=>p.value)}];
  const ceiling=Math.max(...lines.flatMap(l=>l.values.map(v=>Math.abs(v??0))))||1;
  return <section className="sf-dark sf-trend">
    <h3>{metric} {months?"par mois":"par "+group}</h3>
    <div className="sf-scroller"><div className="sf-columns">
      {points.map((point,j)=><div className="sf-col" key={j}>
        <div>{lines.map((l,i)=>{
          const v=l.values[j];
          return <span key={i} title={l.name+" · "+format(v)} style={{background:v===null?"#404040":colors[i],color:v===null?"white":"#101010",height:32+96*Math.abs(v??0)/ceiling}}>{format(v)}</span>
        })}</div>
        <small>{months?month(point.name):point.name}</small>
      </div>)}
    </div></div>
    <div className="sf-legend">{lines.map((l,i)=><span key={i}><i style={{borderColor:colors[i]}}/>{l.name}</span>)}</div>
    <p>{months?heading(date??"")+" · 12 derniers mois disponibles au maximum · "+skipped+" dates exclues":"8 premiers groupes · hauteur en valeur absolue"}</p>
  </section>
}

function Summary({report,metric}:{report:Report;metric:string}){
  const {series,breakdown,distribution}=report.dashboard;
  const last=series.at(-1),prev=series.at(-2);
  if(last&&prev&&last.value!==null&&prev.value!==null){
    const delta=last.value-prev.value;
    const steps=breakdown.map(l=>({name:l.name,a:l.values.at(-2),b:l.values.at(-1)}));
    const leader=steps.map(s=>({name:s.name,d:(s.b??0)-(s.a??0)})).sort((a,b)=>Math.sign(delta)*(b.d-a.d))[0];
    return <>{metric} passe de {format(prev.value)} à {format(last.value)} entre {month(prev.name)} et {month(last.name)}
      {prev.value>0?' ('+(delta>0?'+':'')+format(100*delta/prev.value)+' %)':''}.
      {leader&&delta!==0&&steps.length>1&&steps.every(s=>s.a!=null&&s.b!=null)&&report.total===report.filled&&
        ' '+leader.name+' représente '+format(100*leader.d/delta)+' % de cet écart net.'} Les périodes peuvent être incomplètes.</>;
  }
  if(distribution.length)return <>{distribution[0].name} regroupe {format(distribution[0].count)} fiches sur {format(report.total)} ({format(100*distribution[0].count/report.total)} %).</>;
  return <>{format(report.total)} fiches sélectionnées. {metric} · {format(report.value)}.</>;
}

export default function Dashboard({m,r,ask}:{m:Module;r:Report;ask:()=>void}){
  const d=r.dashboard;
  const title=(field:string)=>heading(field,r.names,m.fields);
  const metric=m.agg==="count"?"Fiches":(m.agg==="mean"?"Moyenne · ":"Somme · ")+title(m.measure);
  const rule=m.fields.find(f=>f.name===m.group)?.rule;
  const dist=d.distribution;
  const groups=dist.length?dist:[{name:"Renseigné",count:r.filled},{name:"Absent",count:r.total-r.filled}];
  const dotCount=Math.round(100*(groups[0]?.count??0)/(r.total||1));
  return <>
    <div className="sf-grid overview63">
      <article className="sf-dark sf-mini">
        <h3>Indicateurs <ChartNoAxesCombined size={17}/></h3>
        <div className="sf-pair">
          <div><strong>{format(r.value)}</strong>{metric}</div>
          <div><strong>{format(d.extra?d.average:r.filled)}</strong>{d.extra?"Moyenne · "+title(d.extra):"Renseignées"}</div>
        </div>
        <MiniLines report={r}/>
      </article>
      <article className="sf-dark sf-mini">
        <h3>{m.group?title(m.group):"Couverture"} <CircleDot size={16}/></h3>
        <div className="sf-pair">
          <div><strong>{format(d.distinct??r.total)}</strong>{d.dimension?title(d.dimension)+" distincts":"Fiches"}</div>
          <div><strong>{format(rule?d.matches:r.total-r.filled)}</strong>{rule?rule.true_value:"Sans valeur"}</div>
        </div>
        <div className="sf-dots" title={groups[0]?.name+" · "+dotCount+" %"} aria-hidden="true">{Array.from({length:100},(_,j)=><i key={j} style={{background:!r.total?"#494949":j*37%100<dotCount?colors[0]:colors[1]}}/>)}</div>
      </article>
      {(d.series.length||r.bars.length)?<PillChart r={r} metric={metric} group={title(m.group)}/>:<article className="sf-dark sf-trend"><h3>Couverture</h3><p>{r.total} fiches · {r.filled} valeurs renseignées</p><p>{m.grain}</p></article>}
    </div>
    {!!r.total&&<div className="sf62-insight"><Sparkles size={21}/><div><b>En bref</b><p><Summary report={r} metric={metric}/></p></div><button onClick={ask}>Voir les analyses <ArrowUpRight size={16}/></button></div>}
  </>;
}
