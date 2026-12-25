import {useEffect,useState} from "react";
import {upload} from "../../services/api";
import {aiLabel,privacyNotice,useAI} from "../../hooks/useAI";

type Reading = {domain:string;entity:string;grain:string;identifiers:string[];dimensions:string[];indicators:string[];relations:string[];rules:string[]};
type Profile = {
  context:{title:string;model_title:string|null;basis:string[];mixed:boolean};
  tables:Record<string,{rows:number;unresolved:number;unit:{description:string;references:string[];keys:string[];dates:string[];measures:string[];dimensions:string[]};columns:Record<string,{n:number;distinct:number;role:string}>;
    rules:{cell:string;condition:string;output:string;rows:number}[];reading:Reading|null}>;
  links:{label:string;status:string;covered:number;distinct:number;missing:number;cardinality:string}[];
  warning:string|null; usage:{model:string;api_calls:number;total_tokens:number|null};
};

const pending = new WeakMap<File,Map<string,Promise<Profile>>>();
function inspect(file:File,headerRow?:number){
  const key=String(headerRow);
  const known=pending.get(file)??new Map<string,Promise<Profile>>();
  pending.set(file,known);
  let request=known.get(key);
  if(!request){
    request=upload<Profile>("/api/agent/discover",file,headerRow,{},360000);
    known.set(key,request);
    void request.finally(()=>known.delete(key)).catch(()=>{});
  }
  return request;
}

export default function Discovery({file,headerRow}:{file:File;headerRow?:number}){
  const [result,setResult]=useState<Profile>();
  const [error,setError]=useState("");
  const [retry,setRetry]=useState(0);
  const ai=useAI();
  useEffect(()=>{
    let live=true;
    setError("");setResult(undefined);
    inspect(file,headerRow).then(data=>{if(live)setResult(data)})
      .catch(e=>{if(live)setError(e.message)});
    return ()=>{live=false};
  },[file,headerRow,retry]);
  const again=<button type="button" onClick={()=>setRetry(x=>x+1)}>Réessayer la lecture métier</button>;
  if(!result)return <p role="status">{error?<>{error} {again}</>:"Lecture métier en cours avec "+aiLabel(ai)+". Tu peux continuer. "+privacyNotice(ai)}</p>;
  const tables=Object.entries(result.tables);
  return <details className="my-3 rounded-xl border border-border bg-white p-3 text-sm">
    <summary className="cursor-pointer font-semibold">Lecture métier · {tables.length} feuille(s) · {result.links.length} lien(s) candidat(s)
    {" · "}{result.context.model_title || result.context.title}</summary>
    <h3 className="mt-3 font-semibold">Finalité du classeur</h3>
    {result.context.model_title&&<p>Hypothèse de l’IA · {result.context.model_title}</p>}
    {result.context.basis.map((v,i)=><p key={i}>Indices du classeur · {v}</p>)}
    <p>{result.usage.model} · {result.usage.api_calls} appel(s) · {result.usage.total_tokens??"?"} tokens. Les interprétations restent à vérifier. {privacyNotice(ai)}</p>
    {result.warning&&<p>{result.warning} {again}</p>}
    {tables.map(([name,t])=><article key={name} className="my-3 border-t border-border pt-2">
      <strong>{name} · {t.rows} lignes</strong>
      <p>{t.unit.description}</p>
      {t.reading&&<p>Entité proposée par l’IA · {t.reading.entity}</p>}
      <p>Clés individuelles candidates · {t.unit.keys.join(", ")||"aucune"}</p>
      <p>Références · {t.unit.references.join(", ")||"aucune"}</p>
      <p>Dimensions · {[...t.unit.dates,...t.unit.dimensions].join(", ")||"—"}</p>
      <p>Mesures numériques · {t.unit.measures.join(", ")||"—"}</p>
      <details><summary>Vérifier les colonnes et les règles</summary>
      {Object.entries(t.columns).map(([c,d])=><p key={c}>{c} · {d.role} · {d.distinct} distinctes sur {d.n} valeurs renseignées</p>)}
      {t.rules.slice(0,15).map(r=><p key={r.cell}>{name}!{r.cell} · {r.condition} → {r.output} · {r.rows} ligne(s)</p>)}
      {t.rules.length>15&&<p>Quinze premières règles sur {t.rules.length}.</p>}
      <p>{t.unresolved} formule(s) non résolue(s)</p></details>
    </article>)}
    {result.links.map(x=><p key={x.label}>{x.label} · {x.cardinality} · {x.covered}/{x.distinct} clés · {x.missing} vides · {x.status==="verified"?"compatible selon les données":"à vérifier, jointure suspendue"}</p>)}
  </details>;
}
