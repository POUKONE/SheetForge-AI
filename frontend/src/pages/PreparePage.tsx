import Discovery from "../components/ui/Discovery";
import {useEffect, useState} from "react";
import type {WorkbookAnalysis} from "../types/workbook";
import {upload, analyzeWorkbook} from "../services/api";
import ReviewPage from "./ReviewPage";
import "./prepare.css";

type Session = {file:File; analysis:WorkbookAnalysis; headerRow?:number};
type Grid = {columns:string[]; total:number; header:number; rows:{line:number; cells:string[]}[]};
type Preview = {count:number; skipped:number; examples:{address:string;before:string;after:string}[];candidate:string|null};
const actions = {cell:"Modifier la cellule",trim:"Nettoyer les espaces",title:"Majuscule à chaque mot",upper:"Tout en majuscules",date:"Convertir les dates (jour/mois/année ou ISO)"};
function letter(n:number):string {
  return (n>26 ? letter(Math.floor((n-1)/26)) : "")+String.fromCharCode(65+(n-1)%26);
}

export default function PreparePage({onBack,review,setReview,...original}:Session & {onBack:()=>void;review:boolean;setReview:(open:boolean)=>void}) {
  const [history,setHistory]=useState<Session[]>([]);
  const current=history.at(-1)??original;
  const {file,headerRow,analysis}=current;
  const [truncated,setTruncated]=useState(false);
  const [sheet,setSheet]=useState(analysis.data_profile.sheets[0]?.sheet_name??"");
  const [page,setPage]=useState(0);
  const [grid,setGrid]=useState<Grid>();
  const [col,setCol]=useState(1);
  const [row,setRow]=useState(0);
  const [value,setValue]=useState("");
  const [op,setOp]=useState("cell");
  const [preview,setPreview]=useState<Preview>();
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  function clear(){setPreview(undefined);setError("")}
  useEffect(()=>{
    let live=true;
    setGrid(undefined);setRow(0);setValue("");clear();
    upload<Grid>("/api/workbooks/prepare",file,headerRow,{sheet,page:String(page)})
      .then(data=>{if(live)setGrid(data)})
      .catch(e=>{if(live)setError(e.message)});
    return ()=>{live=false};
  },[file,sheet,page,headerRow]);
  function select(index:number,line=0,text=""){
    clear();setCol(index);setRow(line);setValue(text);setOp(line?"cell":"trim");
  }
  async function simulate(){
    setBusy(true);clear();
    try{
      setPreview(await upload<Preview>("/api/workbooks/prepare",file,headerRow,
        {sheet,col:String(col),row:String(row),op,value}));
    }catch(e){setError((e as Error).message)}finally{setBusy(false)}
  }
  async function apply(){
    if(!preview?.candidate)return;
    setBusy(true);setError("");
    try{
      const data=Uint8Array.from(atob(preview.candidate),c=>c.charCodeAt(0));
      const next=new File([data],original.file.name.replace(/\.xlsx$/i,"-prepare.xlsx"),{type:file.type});
      const report=await analyzeWorkbook(next,headerRow);
      if(history.length===10)setTruncated(true);
      setHistory(h=>[...h.slice(-9),{file:next,headerRow,analysis:report}]);
      clear();
    }catch(e){setError((e as Error).message)}finally{setBusy(false)}
  }
  function download(){
    const a=document.createElement("a");
    a.href=URL.createObjectURL(file);a.download=file.name;a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),10000);
  }
  if(review)return <ReviewPage {...current} onBack={()=>setReview(false)}/>;
  return <main className="ui prep">
    <div className="pbar"><div><small>PRÉPARATION FACULTATIVE</small>
      <h1>{file.name}</h1><p>{history.length?"Copie de travail":"Fichier original"} · L’original reste intact.</p></div>
      <button disabled={busy} onClick={onBack}>Changer de fichier</button>
      <button disabled={busy} onClick={download}>Télécharger</button>
      <button className="primary" disabled={busy||!!preview?.candidate} onClick={()=>setReview(true)}>Continuer vers la création →</button>
    </div>
    <Discovery file={file} headerRow={headerRow}/>
    <fieldset disabled={busy} aria-busy={busy}>
      <nav className="pbar">{analysis.data_profile.sheets.map(s=>
        <button key={s.sheet_name} aria-pressed={sheet===s.sheet_name} onClick={()=>{setSheet(s.sheet_name);setPage(0);select(1)}}>
          {s.sheet_name} · {s.total_rows}
        </button>)}</nav>
      <div className="pbody"><section>
      {grid?<><div className="ptable"><table><thead><tr><th>#</th>
        {grid.columns.map((c,i)=><th key={i}><button aria-pressed={col===i+1} onClick={()=>select(i+1)}>{letter(i+1)} · {c}</button></th>)}
      </tr></thead><tbody>
      {grid.rows.map(r=><tr key={r.line}><th>{r.line}</th>{r.cells.map((v,i)=>
        <td key={i}><button title={v} aria-label={letter(i+1)+r.line+" "+v} aria-pressed={row===r.line&&col===i+1}
          onClick={()=>select(i+1,r.line,v)}>{v||" "}</button></td>)}</tr>)}
      </tbody></table></div>
      <div className="pbar">
        <button disabled={!page} onClick={()=>setPage(page-1)}>←</button>
        Page {page+1} / {Math.max(1,Math.ceil(grid.total/50))} · {grid.total} lignes
        <button disabled={(page+1)*50>=grid.total} onClick={()=>setPage(page+1)}>→</button>
      </div></>:<p>{error?"Aperçu indisponible":"Lecture de la feuille…"}</p>}
      </section>
      <aside><h2>{grid?.columns[col-1]} · {letter(col)}{row||""}</h2>
      <p>Choisis une cellule ou un en-tête. Les transformations portent sur toute la colonne.</p>
      {grid&&<>
        {row>0&&<pre>{grid.rows.find(r=>r.line===row)?.cells[col-1]||"Cellule vide"}</pre>}
        <select aria-label="Opération" value={op} onChange={e=>{clear();setOp(e.target.value)}}>
          {Object.entries(actions).map(([id,name])=><option key={id} disabled={id==="cell"&&!row} value={id}>{name}</option>)}
        </select>
        {op==="cell"&&<textarea aria-label="Nouvelle valeur" disabled={!row} value={value} onChange={e=>{clear();setValue(e.target.value)}}/>}
        <button disabled={op==="cell"&&!row} onClick={simulate}>Voir l’impact</button>
      </>}
      {busy&&<p role="status">Traitement en cours…</p>}
      {error&&<p role="alert">{error}</p>}
      {preview&&<div><h2>{preview.count} ligne(s) concernée(s)</h2>
        <p>{preview.skipped} cellule(s) protégée(s) ignorée(s) · 10 exemples maximum</p>
        {preview.examples.map(x=><pre key={x.address}>{x.address} · {JSON.stringify(x.before)} → {JSON.stringify(x.after)}</pre>)}
        {preview.candidate&&<button className="primary" onClick={apply}>Appliquer à la copie</button>}
        <button onClick={clear}>Fermer l’aperçu</button></div>}
      <hr/>
      <button disabled={history.length<=Number(truncated)} onClick={()=>{clear();setHistory(history.slice(0,-1))}}>Annuler la dernière modification</button>
      <button disabled={!history.length} onClick={()=>{clear();setTruncated(false);setHistory([])}}>Restaurer l’original</button>
      <p>Historique local limité à 10 versions. Télécharge la copie avant de quitter.</p>
      </aside></div>
    </fieldset>
  </main>;
}
