import {upload} from "./api";

type Reading = {domain:string;role?:string;title?:string;entity:string;grain:string;identifiers:string[];dimensions:string[];indicators:string[];relations:string[];rules:string[]};
export type Business = {title:string;sector:string;description:string;questions:string[];watch:string[];read:Record<string,[number,number]>};
export type Profile = {
  business:Business|null;
  context:{title:string;model_title:string|null;basis:string[];mixed:boolean};
  tables:Record<string,{rows:number;unresolved:number;unit:{description:string;references:string[];keys:string[];dates:string[];measures:string[];dimensions:string[]};columns:Record<string,{n:number;distinct:number;role:string}>;
    rules:{cell:string;condition:string;output:string;rows:number}[];reading:Reading|null}>;
  links:{label:string;status:string;covered:number;distinct:number;missing:number;cardinality:string}[];
  warning:string|null; usage:{model:string;api_calls:number;total_tokens:number|null};
};

const pending = new WeakMap<File,Map<string,Promise<Profile>>>();
/** One request per file, shared by the page and the chat. The server keeps the reading. */
export function inspect(file:File,headerRow?:number){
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
