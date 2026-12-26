import {ArrowRight,Sparkles} from "lucide-react";
import {Bars,Columns} from "./charts";
import {format,heading,month,shortMonth,type Module,type Listing} from "./model";

type Point={name:string;value:number|null};
export type Report=Listing & {dashboard:{
  matches:number|null;dimension:string;distinct:number|null;extra:string|null;average:number|null;
  periods:string[];date:string|null;series:Point[];skipped:number;
  distribution:{name:string;count:number}[];breakdown:{name:string;values:(number|null)[]}[];
}};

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

/** Figures and charts of one module, for the current filters. `explore` is missing when the analyses are not in the app. */
export default function Dashboard({m,r,explore}:{m:Module;r:Report;explore?:()=>void}){
  const d=r.dashboard;
  const title=(field:string)=>heading(field,r.names,m.fields);
  const counted=m.agg==="count";
  const metric=counted?"Nombre de fiches":(m.agg==="mean"?"Moyenne · ":"Somme · ")+title(m.measure);
  const rule=m.fields.find(f=>f.name===m.group)?.rule;
  const tiles:[string,number|null][]=[[metric,r.value]];
  if(!counted)tiles.push(["Nombre de fiches",r.total]);
  if(rule)tiles.push([title(m.group)+" · "+rule.true_value,d.matches]);
  if(d.extra)tiles.push(["Moyenne · "+title(d.extra),d.average]);
  if(d.dimension)tiles.push([title(d.dimension)+" · valeurs distinctes",d.distinct]);
  if(r.total>r.filled)tiles.push(["Fiches sans "+title(m.measure),r.total-r.filled]);
  const series=d.breakdown.length?d.breakdown:[{name:metric,values:d.series.map(p=>p.value)}];
  return <>
    <div className="ws-tiles">{tiles.slice(0,4).map(([name,value])=><div className="ui-card" key={name}><span className="ui-soft">{name}</span><strong>{format(value)}</strong></div>)}</div>
    {!!r.total&&<div className="ws-brief"><Sparkles size={20}/><p><Summary report={r} metric={metric}/></p>
      {explore&&<button className="ui-btn" onClick={explore}>Voir les analyses <ArrowRight size={16}/></button>}</div>}
    <div className="ws-charts">
      {d.series.length>1&&<section className="ui-card wide"><h2>{metric} par mois</h2>
        <p className="ui-soft">{title(d.date??"")} · 12 derniers mois au maximum{d.skipped>0&&" · "+format(d.skipped)+" fiches sans date reconnue"}</p>
        <Columns points={d.series.map(p=>shortMonth(p.name))} series={series}/></section>}
      {r.bars.length>0&&!counted&&<section className="ui-card"><h2>{metric} par {title(m.group)}</h2>
        <p className="ui-soft">{r.bars.length===8?"8 premiers groupes":"Tous les groupes"}</p><Bars items={r.bars}/></section>}
      {d.distribution.length>0&&<section className="ui-card"><h2>Fiches par {title(m.group)}</h2>
        <p className="ui-soft">{format(r.total)} fiches au total</p>
        <Bars items={d.distribution.map(x=>({name:x.name,value:x.count,note:format(100*x.count/r.total)+" %"}))}/></section>}
    </div>
  </>;
}
