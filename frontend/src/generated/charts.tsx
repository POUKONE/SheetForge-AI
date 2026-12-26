import {useEffect,useRef,useState} from "react";
import {format} from "./model";

/** Chart colours, in a fixed order. Four series at most. */
const COLORS=["var(--c1)","var(--c2)","var(--c3)","var(--c4)"];
type Item={name:string;value:number|null;note?:string};

/** Horizontal bars. The length follows the absolute value, the figure is always written. */
export function Bars({items}:{items:Item[]}){
  const top=Math.max(...items.map(x=>Math.abs(x.value??0)))||1;
  return <div className="ch-bars">{items.map((x,i)=><div className="ch-bar" key={i} title={x.name+" · "+format(x.value)+(x.note?" · "+x.note:"")}>
    <span>{x.name}</span><b>{format(x.value)}</b>
    <i className={(x.value??0)<0?"neg":""} style={{width:100*Math.abs(x.value??0)/top+"%"}}/></div>)}</div>;
}

const short=new Intl.NumberFormat("fr-FR",{notation:"compact",maximumFractionDigits:2});
/** Round step giving three or four lines. */
function step(span:number){
  const raw=span/4,unit=10**Math.floor(Math.log10(raw));
  return unit*([1,2,2.5,5,10].find(k=>k*unit>=raw)??10);
}

/** Columns over time, grouped by series. Point at a month, or tap it, to read its values. */
export function Columns({points,series}:{points:string[];series:{name:string;values:(number|null)[]}[]}){
  const [at,setAt]=useState(points.length-1);
  const box=useRef<HTMLDivElement>(null);
  // On a narrow screen, show the latest months first.
  useEffect(()=>{if(box.current)box.current.scrollLeft=box.current.scrollWidth},[points.length]);
  const all=series.flatMap(s=>s.values.map(v=>v??0));
  const high=Math.max(...all,0),low=Math.min(...all,0),gap=step(high-low||1);
  const top=Math.ceil(high/gap-1e-9)*gap||(low<0?0:gap),bottom=Math.floor(low/gap+1e-9)*gap;
  const y=(v:number)=>100*(v-bottom)/(top-bottom);
  const lines=Array.from({length:Math.round((top-bottom)/gap)+1},(_,i)=>bottom+i*gap);
  const read=Math.min(at,points.length-1);
  return <figure>
    <div className="ch-frame">
    <div className="ch-axis" aria-hidden="true">{lines.map(v=><span key={v} style={{bottom:y(v)+"%"}}>{short.format(v)}</span>)}</div>
    <div className="ch-scroll" ref={box}>
      <div className="ch-plot" style={{minWidth:34*points.length}}>
        {lines.map(v=><div key={v} className={"ch-line"+(Math.abs(v)<gap/1e6?" zero":"")} style={{bottom:y(v)+"%"}}/>)}
        {points.map((name,i)=><div key={name} className="ch-slot" tabIndex={0} onMouseEnter={()=>setAt(i)} onFocus={()=>setAt(i)} onClick={()=>setAt(i)}
          aria-label={name+" · "+series.map(s=>s.name+" "+format(s.values[i])).join(", ")}>
          {series.map((s,j)=>{const v=s.values[i]??0;return <i key={s.name}><b className={v<0?"neg":""}
            style={{background:COLORS[j],bottom:y(Math.min(v,0))+"%",height:100*Math.abs(v)/(top-bottom)+"%"}}/></i>})}
        </div>)}
      </div>
      <div className="ch-names" style={{minWidth:34*points.length}} aria-hidden="true">{points.map(p=><span key={p}>{p}</span>)}</div>
    </div></div>
    {series.length>1&&<div className="ch-legend">{series.map((s,j)=><span key={s.name}><i style={{background:COLORS[j]}}/>{s.name}</span>)}</div>}
    <figcaption className="ch-read"><b>{points[read]}</b>{series.map((s,j)=><span key={s.name}>{series.length>1&&<i style={{background:COLORS[j]}}/>}{series.length>1&&s.name+" "}<b>{format(s.values[read])}</b></span>)}</figcaption>
    <details className="ui-soft"><summary>Voir le tableau</summary><div className="ui-table"><table><thead><tr><th>Mois</th>{series.map(s=><th className="num" key={s.name}>{s.name}</th>)}</tr></thead>
      <tbody>{points.map((p,i)=><tr key={p}><td>{p}</td>{series.map(s=><td className="num" key={s.name}>{format(s.values[i])}</td>)}</tr>)}</tbody></table></div></details>
  </figure>;
}
