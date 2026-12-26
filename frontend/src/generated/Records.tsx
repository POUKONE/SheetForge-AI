import {useEffect,useRef,useState} from "react";
import {ArrowDown,ArrowLeft,ArrowRight,ArrowUp,ArrowUpDown,Columns3,LayoutGrid,Plus,Search,Table2,Trash2,X} from "lucide-react";
import {call,format,heading,named,print,type AppInfo,type Module,type Names,type Row} from "./model";
import Analytics from "./Analytics";
import Dashboard,{type Report} from "./Dashboard";

type Linked={index:number;field:string;parent:boolean;total:number;rows:Row[];names:Names};
export type Focus={index:number;row:Row};

function calculated(m:Module,values:string[],field:number){
  const rule=m.fields[field].rule;
  if(!rule)return "—";
  const raw=values[m.fields.findIndex(f=>f.name===rule.input)]?.trim();
  if(!raw)return "—";
  const n=Number(raw.replace(",","."));
  if(!Number.isFinite(n))return "Valeur à vérifier";
  const t=rule.current_threshold;
  const comparisons:Record<string,boolean>={"<":n<t,"<=":n<=t,">":n>t,">=":n>=t,"=":n===t,"<>":n!==t};
  return comparisons[rule.operator]?rule.true_value:rule.false_value;
}

/** A record is called by its own label (« Lyon »), else by its key (« CMD00001 »). Categories and codes of other modules do not name it. */
function nameOf(m:Module,row:Row,names?:Names){
  const key=m.fields.findIndex(f=>f.key);
  const at=m.fields.findIndex((f,i)=>f.kind==="text"&&!f.formula&&!f.key&&!names?.[f.name]&&f.distinct>Math.max(1,(m.fields[key]?.distinct??0)/10)&&row.values[i]!=null);
  const i=at>=0?at:key;
  return i>=0?named(names,m.fields[i].name,row.values[i]??null):"Fiche #"+row.id;
}

/** One record in a side panel: read, change, delete, and reach the records linked to it. */
function Panel({app,index,appKey,names,row,options,daily,ready,busy,error,save,close,reach}:{app:AppInfo;index:number;appKey:string;names?:Names;row:Row;options:string[];daily:boolean;
  ready:boolean;busy:boolean;error:string;save:(values:string[],remove:boolean)=>void;close:()=>void;reach:(f:Focus)=>void}){
  const m=app.modules[index];
  const [values,set]=useState(m.fields.map((_,i)=>String(row.values[i]??"")));
  const [review,setReview]=useState<"save"|"delete"|null>(null);
  const [linked,setLinked]=useState<Linked[]>([]);
  const dialog=useRef<HTMLDialogElement>(null);
  useEffect(()=>{if(!dialog.current?.open)dialog.current?.showModal()},[]);
  useEffect(()=>{
    if(!row.id||!app.links.length)return;
    let live=true;
    // Optional: the record itself stays usable without them.
    call<Linked[]>(appKey,"linked?"+new URLSearchParams({index:String(index),id:String(row.id)})).then(r=>{if(live)setLinked(r)}).catch(()=>{});
    return ()=>{live=false};
  },[appKey,index,row.id,app.links.length]);
  const change=(i:number,v:string)=>set(values.map((x,j)=>j===i?v:x));
  const dirty=values.some((v,i)=>v!==String(row.values[i]??""));
  return <dialog ref={dialog} className="ui ws-panel" aria-labelledby="panel-title" onCancel={e=>{e.preventDefault();if(!busy)close()}}>
    <header><div><h2 id="panel-title">{row.id?nameOf(m,row,names):"Nouvelle fiche"}</h2>
      <p className="ui-soft">{m.title}{row.id>0&&" · fiche #"+row.id}{row.source?" · ligne Excel "+row.source:row.id?" · ajoutée dans l’application":""}</p></div>
      <button className="ui-btn plain icon" disabled={busy} onClick={close} aria-label="Fermer"><X size={20}/></button></header>
    <div className="ws-panel-body">
      {error&&<p role="alert" className="ui-alert">{error}</p>}
      {review==="delete"?<p role="alert" className="ui-alert">Supprimer définitivement cette fiche ? Ton fichier Excel d’origine ne change pas.</p>:
      <fieldset disabled={busy} className="ui-stack">
        {review&&<p className="ui-soft">Relis les valeurs avant d’enregistrer.</p>}
        {m.fields.map((f,i)=>{
          const fixed=!m.editable||!!review||f.rule||(row.id>0&&f.key);
          const old=row.values[i]??null,known=names?.[f.name]?.[values[i]];
          const list=f.name===m.group?options.filter(x=>x!=="(vide)"):Object.keys(names?.[f.name]??{});
          const day=f.kind==="date"&&(values[i]?/^\d{4}-\d{2}-\d{2}$/.test(values[i]):daily);
          const common={className:"ui-input",value:values[i],onChange:(e:{target:{value:string}})=>change(i,e.target.value)};
          return <label className="ui-field" key={f.name}><span>{heading(f.name,names,m.fields)}{f.key?" · clé":f.rule?" · calculé":""}</span>
            {fixed?<span className="ws-value">{review&&values[i]!==String(old??"")&&!f.rule&&<del>{print(old)}</del>}
              {f.rule?(m.editable?calculated(m,values,i):print(old)):known??(values[i]?old!==null&&values[i]===String(old)?print(old):values[i]:"—")}{known&&<small> {values[i]}</small>}</span>:
            f.kind==="bool"?<select {...common}><option value="">Non renseigné</option><option value="true">Oui</option><option value="false">Non</option></select>:
            <><input {...common} type={day?"date":"text"} inputMode={f.kind==="number"?"decimal":undefined} list={!day&&list.length?"list-"+i:undefined}
              placeholder={f.kind==="date"?"AAAA-MM-JJ":f.kind==="number"?"Nombre":""}/>
              {!day&&list.length>0&&<datalist id={"list-"+i}>{list.map(x=><option key={x} value={x}>{names?.[f.name]?.[x]}</option>)}</datalist>}
              {known&&<small>{known}</small>}</>}</label>;
        })}
      </fieldset>}
      {!review&&linked.map((l,i)=>{const other=app.modules[l.index];return <section key={i} className="ws-linked"><h3>{l.parent?"Rattachée à":other.title+" · "+format(l.total)}</h3>
        {l.rows.map(r=><button key={r.id} type="button" disabled={dirty} title={dirty?"Enregistre ou annule d’abord tes changements":undefined} onClick={()=>reach({index:l.index,row:r})}>
          <span><b>{nameOf(other,r,l.names)}</b><small>{other.fields.map((f,j)=>[f,j] as const).filter(([f])=>f.name!==l.field&&!f.key).map(([f,j])=>named(l.names,f.name,r.values[j])).filter(v=>v!==nameOf(other,r,l.names)).slice(0,3).join(" · ")}</small></span><ArrowRight size={16}/></button>)}
        {!l.rows.length&&<p className="ui-soft">Aucune fiche.</p>}
        {l.total>l.rows.length&&<p className="ui-soft">{l.rows.length} premières fiches affichées.</p>}</section>})}
    </div>
    {m.editable&&<footer>{review?<><button className="ui-btn" disabled={busy} onClick={()=>setReview(null)}>Annuler</button>
      <button className={"ui-btn"+(review==="delete"?" danger":" primary")} disabled={busy||!ready} onClick={()=>save(values,review==="delete")}>{busy?"Enregistrement…":review==="delete"?"Supprimer la fiche":"Enregistrer"}</button></>:
      <>{row.id>0?<button className="ui-btn danger" onClick={()=>setReview("delete")}><Trash2 size={16}/> Supprimer</button>:<span/>}
        <button className="ui-btn primary" disabled={!dirty} onClick={()=>setReview("save")}>Vérifier <ArrowRight size={16}/></button></>}</footer>}
  </dialog>;
}

/** Overview, records or analyses of one module. The filters are kept from one tab to the next. */
export default function ModuleView({app,index,appKey,view,focus,changed,go,ask,explore,reach}:{app:AppInfo;index:number;appKey:string;view:string;focus?:Row;
  changed:()=>void;go:(view:string,index?:number)=>void;ask?:()=>void;explore?:()=>void;reach:(f:Focus)=>void}){
  const m=app.modules[index];
  const listing=view==="records",hasRecords=!app.tabs||app.tabs.includes("records");
  const [q,setQ]=useState("");
  const [category,setCategory]=useState("");
  const [period,setPeriod]=useState("");
  const [page,setPage]=useState(0);
  const [sort,setSort]=useState(-1);
  const [desc,setDesc]=useState(false);
  const [hidden,setHidden]=useState<string[]>([]);
  const [cards,setCards]=useState(()=>window.innerWidth<720);
  const [data,setData]=useState<Report>();
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  const [edit,setEdit]=useState<Row|undefined>(focus);
  const [version,setVersion]=useState(0);
  const [saveError,setSaveError]=useState("");
  const [tick,refresh]=useState(0);
  const names=data?.names;
  useEffect(()=>{
    let live=true;
    setError("");
    const id=setTimeout(()=>{
      const args=new URLSearchParams({index:String(index),page:String(listing?page:0),q,category,period:view==="analytics"?"":period,sort:String(listing?sort:-1),descending:String(listing?desc:true)});
      call<Report>(appKey,"rows?"+args).then(r=>{if(live){setData(r);setVersion(v=>v||r.version)}}).catch(e=>{if(live){setData(undefined);setError(e.message)}});
    },180);
    return ()=>{live=false;clearTimeout(id)};
  },[appKey,index,q,category,period,sort,desc,page,tick,view,listing]);
  function begin(row:Row){if(data){setSaveError("");setVersion(data.version);setEdit(row)}}
  async function save(values:string[],remove:boolean){
    if(!edit)return;
    setSaveError("");setBusy(true);
    try{
      await call(appKey,"records","POST",{index,version,values,confirmed:true,id:edit.id||null,action:remove?"delete":edit.id?"edit":"add"});
      setEdit(undefined);refresh(x=>x+1);changed();
    }catch(e){setSaveError((e as Error).message)}finally{setBusy(false)}
  }
  const filter=(set:(v:string)=>void)=>(e:{target:{value:string}})=>{set(e.target.value);setPage(0)};
  const title=(f:string)=>heading(f,names,m.fields);
  const fields=m.fields.map((f,i)=>({f,i})).filter(({f})=>!hidden.includes(f.name));
  const show=(row:Row,i:number)=>{
    const f=m.fields[i],v=row.values[i]??null,text=typeof v==="number"?format(v):named(names,f.name,v);
    return f.name===m.group&&v!==null?<span className={"ui-badge"+(f.rule?.true_value===v?" warm":"")}>{text}</span>:text;
  };
  const rows=data?.rows.slice(0,listing?25:5)??[];
  const pages=Math.max(1,Math.ceil((data?.total??0)/25));
  const filtered=!!(q||category||period);
  const table=<div className="ui-table"><table><thead><tr>{fields.map(({f,i})=><th key={f.name} className={f.kind==="number"?"num":""} title={f.meaning||undefined} aria-sort={listing&&sort===i?desc?"descending":"ascending":undefined}>
      {listing?<button onClick={()=>{setSort(i);setDesc(i===sort&&!desc);setPage(0)}}>{title(f.name)}{sort===i?desc?<ArrowDown size={13}/>:<ArrowUp size={13}/>:<ArrowUpDown size={13}/>}</button>:title(f.name)}</th>)}</tr></thead>
    <tbody>{rows.map(r=><tr key={r.id} className="open" tabIndex={0} aria-label={"Ouvrir "+nameOf(m,r,names)} onClick={()=>begin(r)} onKeyDown={e=>{if(e.key==="Enter")begin(r)}}>
      {fields.map(({f,i})=><td key={f.name} className={f.kind==="number"?"num":""} title={print(r.values[i]??null)}>{show(r,i)}</td>)}</tr>)}</tbody></table></div>;
  const list=<div className="ws-cards">{rows.map(r=><button key={r.id} className="ui-card" onClick={()=>begin(r)}><b>{nameOf(m,r,names)}</b>
    <dl>{fields.filter(({f,i})=>named(names,f.name,r.values[i]??null)!==nameOf(m,r,names)).slice(0,6).map(({f,i})=><div key={f.name}><dt>{title(f.name)}</dt><dd>{show(r,i)}</dd></div>)}</dl></button>)}</div>;
  return <div className="ws-page">
    <header className="ws-head"><div><h1>{view==="analytics"?"Analyses · "+m.title:m.title}</h1>
      {view==="overview"&&app.about&&<p className="ui-soft">{app.about}</p>}
      {listing&&!m.editable&&<p className="ui-soft">Lecture seule</p>}</div>
      {view!=="analytics"&&m.editable&&<button className="ui-btn primary" disabled={!data} onClick={()=>begin({id:0,source:null,values:[]})}><Plus size={18}/> Nouvelle fiche</button>}
    </header>
    <div className="ws-filters">
      {app.modules.length>1&&<select className="ui-input ws-module" aria-label="Module" value={index} onChange={e=>go(view,Number(e.target.value))}>{app.modules.map((x,i)=><option key={x.sheet} value={i}>{x.title}</option>)}</select>}
      <label className="ws-search"><Search size={17}/><input className="ui-input" type="search" aria-label="Rechercher" maxLength={500} placeholder="Rechercher" value={q} onChange={filter(setQ)}/></label>
      {m.group&&<select className="ui-input" aria-label={title(m.group)} value={category} onChange={filter(setCategory)}>
        <option value="">{title(m.group)} · tout</option>{(data?.options??(category?[category]:[])).map(s=><option key={s} value={s}>{named(names,m.group,s)}</option>)}</select>}
      {view!=="analytics"&&(data?.dashboard.periods.length||period)?<select className="ui-input" aria-label="Période" value={period} onChange={filter(setPeriod)}>
        <option value="">Tous les mois</option>{(data?.dashboard.periods??[period]).map(p=><option key={p} value={p}>{p.split("-").reverse().join("/")}</option>)}</select>:null}
      {listing&&<>
        <select className="ui-input ws-sort" aria-label="Trier par" value={sort<0?"":sort+(desc?"d":"a")} onChange={e=>{const v=e.target.value;setSort(v?parseInt(v):-1);setDesc(v.endsWith("d"));setPage(0)}}>
          <option value="">Ordre du classeur</option>{m.fields.flatMap((f,i)=>[<option key={i+"a"} value={i+"a"}>{title(f.name)} ↑</option>,<option key={i+"d"} value={i+"d"}>{title(f.name)} ↓</option>])}</select>
        <div className="ws-tools"><button className="ui-btn icon" aria-label={cards?"Afficher en tableau":"Afficher en cartes"} title={cards?"Afficher en tableau":"Afficher en cartes"} onClick={()=>setCards(!cards)}>{cards?<Table2 size={18}/>:<LayoutGrid size={18}/>}</button>
        <details className="ws-pick"><summary className="ui-btn icon" aria-label="Choisir les champs affichés" title="Champs affichés"><Columns3 size={18}/></summary>
          <div className="ui-card">{m.fields.map(f=><label className="ui-check" key={f.name}><input type="checkbox" checked={!hidden.includes(f.name)} disabled={fields.length===1&&!hidden.includes(f.name)}
            onChange={e=>setHidden(e.target.checked?hidden.filter(x=>x!==f.name):[...hidden,f.name])}/>{title(f.name)}</label>)}</div></details></div></>}
      {filtered&&<button className="ui-btn plain" onClick={()=>{setQ("");setCategory("");setPeriod("");setPage(0)}}>Effacer les filtres</button>}
    </div>
    {error&&<p role="alert" className="ui-alert">{error}</p>}
    {!data?!error&&<p role="status" className="ui-soft">Lecture des données…</p>:view==="analytics"?
      <Analytics appKey={appKey} index={index} version={data.version} m={m} names={names} q={q} category={category} categoryName={named(names,m.group,category)} ask={ask}/>:<>
      {view==="overview"&&<Dashboard m={m} r={data} explore={explore}/>}
      <section className={listing?"ui-stack":"ui-card ui-stack"}>
        {!listing&&<div className="ui-row between"><h2>Dernières fiches</h2>{hasRecords&&<button className="ui-btn plain" onClick={()=>go("records")}>Tout voir <ArrowRight size={16}/></button>}</div>}
        {!data.total?<div className="ws-none"><p>{filtered?"Aucune fiche ne correspond à ces filtres.":"Aucune fiche pour l’instant."}</p></div>:cards?list:table}
        {listing&&!!data.total&&<div className="ui-row between"><span className="ui-soft">{format(data.total)} fiches · page {page+1} sur {pages}</span>
          <div className="ui-row"><button className="ui-btn icon" disabled={!page} onClick={()=>setPage(page-1)} aria-label="Page précédente"><ArrowLeft size={17}/></button>
            <button className="ui-btn icon" disabled={page+1>=pages} onClick={()=>setPage(page+1)} aria-label="Page suivante"><ArrowRight size={17}/></button></div></div>}
      </section></>}
    {edit&&<Panel key={edit.id} app={app} index={index} appKey={appKey} names={names} row={edit} options={data?.options??[]} ready={!!version}
      daily={!!data?.rows.length&&data.rows.every(r=>m.fields.every((f,i)=>f.kind!=="date"||r.values[i]==null||/^\d{4}-\d{2}-\d{2}$/.test(String(r.values[i]))))}
      busy={busy} error={saveError} save={save} close={()=>setEdit(undefined)} reach={reach}/>}
  </div>;
}
