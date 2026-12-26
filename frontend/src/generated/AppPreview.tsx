import {ChartColumn,LayoutDashboard,Settings2,Sparkles,Table2} from "lucide-react";
import {heading,type Tab} from "./model";
import "./preview.css";

export type PreviewModule={title:string;count:string;metric:string;editable:boolean};
const OPTIONAL={records:["Fiches",Table2],analytics:["Analyses",ChartColumn],assistant:["Assistant",Sparkles]} as const;

/** Outline of the future app. It shows names and tabs, never invented figures. */
export default function AppPreview({title,tabs,modules}:{title:string;tabs:Tab[];modules:PreviewModule[]}){
  const first=modules[0];
  return <div className="pv" aria-hidden="true">
    <div className="pv-side"><b>{title||"Mon application"}</b>
      <span className="on"><LayoutDashboard size={14}/>Accueil</span>
      {(["records","analytics","assistant"] as const).filter(t=>tabs.includes(t)).map(t=>{const [name,Icon]=OPTIONAL[t];return <span key={t}><Icon size={14}/>{name}</span>})}
      <span><Settings2 size={14}/>Réglages</span>
      <small>Données</small>
      {modules.slice(0,6).map((m,i)=><span key={i}>{heading(m.title)||"Sans nom"}</span>)}
    </div>
    <div className="pv-main"><b>{first?heading(first.title):"Aucune feuille choisie"}</b>
      <div className="pv-tiles">{[first?.metric,first&&"Nombre · "+first.count].filter(Boolean).map(x=><div key={x}><small>{x}</small><i/></div>)}</div>
      <div className="pv-chart">{[38,55,46,72,60,88,70].map((h,i)=><i key={i} style={{height:h+"%"}}/>)}</div>
      {[0,1,2].map(i=><div className="pv-line" key={i}><i/><i/><i/></div>)}
    </div>
  </div>;
}
