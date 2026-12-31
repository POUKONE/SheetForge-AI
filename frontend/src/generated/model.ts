import {authHeader} from "../account/supabase";
import {base,OFFLINE,watchSession} from "../services/api";
export type Value=string|number|boolean|null;
export type Field={name:string;meaning?:string;unit?:string;kind:string;role:string;distinct:number;key:boolean;formula:boolean;replacements:number;
  rule:null|{input:string;operator:string;current_threshold:number;true_value:string;false_value:string}};
export type Module={sheet:string;title:string;grain:string;fields:Field[];measure:string;group:string;agg:"count"|"sum"|"mean";editable:boolean};
export type Proposal={title:string;about:string;modules:(Omit<Module,"title"|"agg">&{title?:string;agg?:Module["agg"];role?:string;useful?:boolean;rows:number;unresolved:number})[];links:{sheet:string;key:string;parent:string;target:string;label:string;name?:string|null}[]};
/** Optional tabs. The overview and the settings are always there. */
export type Tab="analytics"|"records"|"assistant";
export const TABS:Tab[]=["analytics","records","assistant"];
export type AppInfo={title:string;about?:string;version:number;tabs?:Tab[];modules:Module[];links:{child:number;parent:number;label:string}[]};
/** Readable names of linked codes, by column: {Code_Magasin:{M01:"Lyon"}}. */
export type Names=Record<string,Record<string,string>>;
export type Row={id:number;source:number|null;values:Value[]};
export type Listing={total:number;value:number|null;filled:number;rows:Row[];bars:{name:string;value:number|null}[];options:string[];names?:Names;version:number};
export class ApiError extends Error{
  status:number;
  constructor(message:string,status:number){super(message);this.status=status}
}
export async function call<T>(key:string,path:string,method="GET",payload?:unknown):Promise<T>{
  const r=await fetch(base+(path.startsWith("/")?path:"/api/apps/"+path),{method,headers:{...await authHeader(),"X-App-Key":key,"Content-Type":"application/json"},
    body:payload?JSON.stringify(payload):undefined,cache:"no-store"}).catch(()=>{throw new Error(OFFLINE)});
  if(!r.ok){
    watchSession(r.status);
    const detail=(await r.json().catch(()=>({}))).detail;
    throw new ApiError(typeof detail==="string"?detail:"Action impossible. Vérifie les valeurs saisies, puis réessaie.",r.status);
  }
  if(path==="export")return new File([await r.blob()],"Application.xlsx",{type:r.headers.get("Content-Type")||""}) as T;
  return r.json();
}
/** « Montant_HT » becomes « Montant HT ». A code shown by its name loses its « Code »: « Magasin ». Same rule in names.py. */
export function heading(field:string,names?:Names,fields:Field[]=[]){
  const plain=(s:string)=>s.replace(/_+/g," ").trim()||s;
  const full=plain(field);
  if(!names?.[field])return full;
  const short=full.replace(/^(code|id|identifiant|r[ée]f[ée]rence|r[ée]f|num[ée]ro|num)\s+(d[eu]s?\s+(la\s+)?|d['’]|l['’])?|\s+(code|id)$/gi,"").trim();
  if(!short||short===full||fields.some(f=>f.name!==field&&plain(f.name).toLowerCase()===short.toLowerCase()))return full;
  return short[0].toUpperCase()+short.slice(1);
}
export const format=(n:number|null)=>n===null?"—":new Intl.NumberFormat("fr-FR",{maximumFractionDigits:2}).format(n);
/** Days are stored as « 2026-11-30 », followed by midnight in the oldest apps. */
const day=(s:string)=>s.replace(/^(\d{4})-(\d{2})-(\d{2})(T00:00:00)?$/,"$3/$2/$1");
export const print=(v:Value)=>v===null?"—":typeof v==="boolean"?(v?"Oui":"Non"):day(String(v));
export const named=(names:Names|undefined,field:string,v:Value)=>names?.[field]?.[String(v)]??print(v);

export type OwnedApp={key:string;title:string;created:number};
export async function saveExcel(key:string,title:string){
  const file=await call<File>(key,"export");
  const a=document.createElement("a");
  a.href=URL.createObjectURL(file);a.download=(title.replace(/[\\/:*?"<>|]+/g," ").trim()||"Application")+".xlsx";a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),10000);
}
const monthName=(s:string,style:Intl.DateTimeFormatOptions)=>new Intl.DateTimeFormat("fr-FR",{...style,timeZone:"UTC"}).format(new Date(s+"-01T00:00:00Z"));
/** « 2026-01 » becomes « janvier 2026 », or « janv. 26 » under a chart. */
export const month=(s:string)=>monthName(s,{month:"long",year:"numeric"});
export const shortMonth=(s:string)=>monthName(s,{month:"short",year:"2-digit"});
