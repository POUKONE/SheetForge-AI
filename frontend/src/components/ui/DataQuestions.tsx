import { useEffect, useRef, useState } from "react";
import { MessageSquare, Send, RotateCcw, LoaderCircle } from "lucide-react";
import type { SheetProfile } from "../../types/workbook";
import { upload } from "../../services/api";
import { inspect, type Business } from "../../services/discovery";
import { aiLabel, modelLabel, privacyNotice, useAI } from "../../hooks/useAI";

type Answer = {
  text?: string;
  questions?: string[];
  commentary?: string[];
  baseline_filter?: {column:string;comparison:string;value:string|number};
  ai_notice?: string;
  reading_origin?: string;

  study?: {plan:{measure?:string;group?:string;where?:Record<string,string>};months:string[]|null};
  requires_human_review?: boolean;
  overview?: string[];
  focus?: {sheet:string; row:number};
  kind?: string;
  additional?: Answer[];
  choices?: string[];
  status_count?: boolean;
  sources?: string[];
  insight?: string | null;
  label: string;
  worksheet: string;
  engine: string;
  context_id: string;
  matched: number;
  total: number;
  groups: number;
  usage: {model?: string; duration_ms?: number; api_calls: number; total_tokens: number | null};
  plan: {source_sheet?:string;filters?:{column:string;comparison:string;value:string|number}[];operation: string; column: string | null; group_by: string | null;
    order: string; filter_column: string | null; comparison: string | null; value: string | number | null};
  rows: {group: string | number | null; result: number | null; rows: number; missing: number}[];
};
type Props = {file: File; sheets: SheetProfile[]; headerRow?: number};
type Turn = {question: string; answer?: Answer; error?: string};
const numbers = new Intl.NumberFormat("fr-FR", {maximumSignificantDigits: 12});
const fmt = (n: number | null) => n === null ? "indisponible" : numbers.format(n);

/** The written answer first, then the verified figures it relies on. */
function Reply({data}: {data: Answer}) {
  const grouped = !data.overview && data.plan.group_by;
  return <>
    <div className="space-y-3 leading-relaxed">{data.text!.split(/\n+/).map((p,i) => <p key={i}>{p}</p>)}</div>
    {data.kind !== "talk" && <>
      {grouped && <Groups data={data}/>}
      {!data.overview && !grouped && <p className="mt-3 text-sm text-muted">{data.label} · <strong className="text-primary">{fmt(data.rows[0].result)}</strong></p>}
      <details className="mt-3 text-sm text-muted"><summary className="cursor-pointer">Voir les chiffres vérifiés et le calcul</summary>
        <div className="mt-2"><ResponseBubble data={data}/></div></details>
    </>}
  </>;
}

function Groups({data: {plan, rows, groups}}: {data: Answer}) {
  return <>
      <div className="my-3 max-h-64 overflow-auto rounded-lg border border-border">
        <table className="w-full text-left text-sm">
          <thead className="sticky top-0 bg-gray-100"><tr>
            <th className="p-2">{plan.group_by}</th><th className="p-2">Résultat</th>
            <th className="p-2">Lignes</th><th className="p-2">Valeurs absentes</th>
          </tr></thead>
          <tbody>{rows.map((r,i) => <tr key={i} className="border-t border-border">
            <td className="p-2">{r.group ?? "(vide)"}</td><td className="p-2 font-semibold">{fmt(r.result)}</td>
            <td className="p-2">{r.rows}</td><td className="p-2">{r.missing}</td></tr>)}</tbody>
        </table>
      </div>
      {rows.length < groups && <p>{rows.length} groupes affichés sur {groups}.</p>}
  </>;
}

function settings({plan, months}: NonNullable<Answer["study"]>) {
  const where = Object.entries(plan.where ?? {}).map(([k,v]) => k + " = " + v);
  return [plan.measure && "Mesure · " + plan.measure, plan.group && "Regroupement · " + plan.group,
    months?.length ? "Période · " + months.join(" à ") : "", "Filtres · " + (where.join(", ") || "aucun")].filter(Boolean) as string[];
}

function ResponseBubble({data}: {data: Answer}) {
  if (data.overview) return <>
    <p className="font-semibold">{data.worksheet}</p>
    <ul className="mt-2 list-disc space-y-2 pl-4">{data.overview.map((line,i) => <li key={i}>{line}</li>)}</ul>
    {data.study&&<details className="mt-2 text-xs"><summary>Voir les réglages du calcul</summary>
      {settings(data.study).map(line => <p key={line} className="mt-1">{line}</p>)}</details>}
    {data.requires_human_review&&<p className="font-semibold">C’est à toi de décider. Rien n’a été modifié.</p>}
    <p className="mt-2 text-xs text-muted">{data.usage.api_calls ? "Aucune donnée modifiée" : "Calcul direct, sans IA"}</p>
  </>;
  const {plan, rows, matched} = data;
  const filter = plan.filter_column
    ? " pour " + plan.filter_column + " " + plan.comparison + " " + plan.value : "";
  const column = "« " + plan.column + " »";
  const labels: Record<string,string> = {
    sum: "La somme de " + column, avg: "La moyenne de " + column,
    min: "Le minimum de " + column, max: "Le maximum de " + column,
    distinct: "Le nombre de valeurs distinctes dans " + column,
    missing: "Le nombre de valeurs absentes dans " + column, count: "Le nombre de lignes"
  };
  return <>
    {data.commentary&&<section className="mb-3 rounded-xl bg-emerald-50 p-3 text-emerald-950">
      <strong>{data.reading_origin}</strong>
      {data.commentary.map((line,i)=><p key={i} className="mt-1">{line}</p>)}
    </section>}
    <p className="mb-2 break-words text-xs font-medium text-muted">{data.label}</p>
    {data.insight && <p className="mb-3 leading-relaxed">{data.insight}</p>}
    {plan.group_by ? <Groups data={data}/> : data.status_count ? null : <>
      <p>{labels[plan.operation]}{filter} est {rows[0].result === null ? "" : "de "}
        <strong className="text-primary">{fmt(rows[0].result)}</strong>.</p>
      {rows[0].missing > 0 && plan.operation !== "missing" &&
        <p className="text-sm">{rows[0].missing} valeurs absentes exclues du calcul.</p>}
    </>}
    <details className="mt-2 text-xs text-muted">
      <summary className="cursor-pointer">{data.worksheet} · {fmt(matched)} / {fmt(data.total)} lignes · Vérifier le calcul</summary>
      <p className="my-2">{data.label}</p>
        {data.sources?.map(s => <p key={s}>{s}</p>)}
    </details>
  </>;
}

function Conversation({file, sheets, headerRow}: Props) {
  const [turns,setTurns] = useState<Turn[]>([]);
  const [input,setInput] = useState("");
  const [mode,setMode] = useState<"auto"|"qwen">("auto");
  const [busy,setBusy] = useState(false);
  const ai = useAI(busy);
  const log = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const [business,setBusiness] = useState<Business|null>(null);
  const remote = !!ai?.hosted;
  useEffect(() => {
    if (!remote) return;
    let live = true;
    // The reading is optional here: questions work without it.
    inspect(file,headerRow).then(p => {if (live) setBusiness(p.business)}).catch(() => {});
    return () => {live = false};
  }, [file, headerRow, remote]);
  const history = [...turns].reverse();
  const focused = history.find(t => t.answer && !["clarify","talk","meaning"].includes(t.answer.kind ?? ""))?.answer;
  const last = focused?.plan ? focused : undefined;
  const previous = last?.study || last?.additional || last?.focus ? undefined : last;
  useEffect(() => {
    const node = log.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [turns, busy]);

  async function send(text: string) {
    const question = text.trim();
    if (!question || busy) return;
    setTurns([...turns, {question}]);
    setBusy(true);
    setInput("");
    const fields: Record<string,string> = {message:question, mode, conversation:"true", interactive:"true",discovery_mode:"hybrid"};
    if (focused?.study) {
      fields.previous_study=JSON.stringify(focused.study);
      fields.context_id=focused.context_id;
    }
    if (focused?.focus) {
      fields.focus=JSON.stringify(focused.focus);
      fields.context_id=focused.context_id;
    }
    if (previous) {
      fields.previous_plan = JSON.stringify({...previous.plan,source_sheet:previous.plan.source_sheet||previous.worksheet});
      fields.context_id = previous.context_id;
      if(previous.baseline_filter)fields.baseline_filter=JSON.stringify(previous.baseline_filter);
    }
    try {
      const answer = await upload<Answer>("/api/agent/query", file, headerRow, fields, 270000);
      if (!answer.context_id || (!answer.overview && !answer.rows?.length)) throw new Error("La réponse est incomplète. Repose ta question.");
      setTurns([...turns, {question, answer}]);
    } catch (e) {
      setTurns([...turns, {question, error: e instanceof Error ? e.message : "Réponse indisponible."}]);
    } finally {
      setBusy(false);
      field.current?.focus();
    }
  }

  const prompts: string[] = ["Que représente une ligne ?", "Explore les relations"];
  if (previous?.plan.column && ["min","max","avg","sum"].includes(previous.plan.operation))
    prompts.unshift(previous.plan.operation === "avg" ? "Et la somme ?" : "Et la moyenne ?");
  if (previous?.plan.group_by && previous.plan.operation === "sum") prompts.unshift("Explique cet écart");
  if (previous?.plan.filter_column || previous?.label.includes(" = ")) prompts.unshift("Sans filtre");
  if (previous?.plan.group_by && previous.groups > 3) prompts.unshift("Top 3");

  if(previous?.plan && ["sum","avg","min","max","count","distinct","missing"].includes(previous.plan.operation)){
    prompts.unshift("Explique ce résultat");
    if(previous.plan.filters?.some(c=>c.column.startsWith("Mois · "))) prompts.unshift("Tous les mois");
    if(previous.plan.filters?.length) prompts.push("Sans filtre");
  }
  // Follow-ups written for the last answer, or first ideas drawn from the workbook.
  const written = turns.length ? turns[turns.length-1].answer?.questions : business?.questions;
  if (written?.length) prompts.unshift(...written);
  return <>
    <div role="log" aria-label="Échanges avec SheetForge" aria-live="polite" ref={log}
      className="min-h-0 flex-1 space-y-4 overflow-y-auto overscroll-contain bg-gray-50 p-4">
      <div className="w-fit max-w-[94%] rounded-2xl rounded-tl-sm border border-border bg-white p-4">
        {business && <p className="mb-3 leading-relaxed">J’ai lu ton classeur. {business.description}</p>}
        <p>Je recherche dans <strong>{sheets.length === 1 ? "la feuille du classeur" : "les "+sheets.length+" feuilles"}</strong>. Après un calcul, tu peux préciser un autre groupe ou une autre période. « Explique ce résultat » détaille le calcul.</p>
        <details className="mt-2 text-sm text-muted"><summary className="cursor-pointer">Feuilles et colonnes</summary>
          {sheets.map(s => <div key={s.sheet_name} className="mt-2">
            <strong>{s.sheet_name} · {fmt(s.total_rows)} lignes</strong>
            <p>{s.columns.map(c=>c.column_name).join(" · ")}</p>
          </div>)}
        </details>
      </div>
      {turns.map((turn,i) => <div key={i} className="space-y-3">
        <p className="ml-auto w-fit max-w-[88%] whitespace-pre-wrap break-words rounded-2xl rounded-tr-sm bg-primary px-4 py-3 text-white">
          {turn.question}
        </p>
        <div className="w-fit max-w-[96%] break-words rounded-2xl rounded-tl-sm border border-border bg-white p-4">
          {turn.answer ? <>
            {turn.answer.text ? <Reply data={turn.answer}/> : <ResponseBubble data={turn.answer}/>}
            {turn.answer.ai_notice && <p className="mt-2 text-xs text-muted">{turn.answer.ai_notice}</p>}
            {turn.answer.additional?.map((extra,i) => <div key={i} className="mt-4 border-t border-border pt-3"><ResponseBubble data={extra}/></div>)}
            {turn.answer.choices?.map(choice => <button key={choice} type="button" disabled={busy}
              onClick={() => send(choice)}
              className="mt-2 block w-full rounded-lg border border-border p-3 text-left text-sm font-medium text-primary hover:bg-gray-50 disabled:opacity-50">{choice}</button>)}
            {turn.answer.usage.model && turn.answer.usage.api_calls > 0 && <p className="mt-3 text-xs text-muted">
              Avec l’aide de {modelLabel(turn.answer.usage.model)}
              {turn.answer.usage.duration_ms !== undefined && " · " + (turn.answer.usage.duration_ms/1000).toFixed(1) + " s"}
            </p>}
          </> : turn.error ?
            <><p role="alert">{turn.error}</p>
              <button type="button" className="mt-2 text-sm font-semibold text-primary" disabled={busy}
                onClick={() => {setInput(turn.question); field.current?.focus();}}>Reformuler</button></> :
            <span className="flex items-center gap-2"><LoaderCircle className="animate-spin" size={18}/> Je vérifie les données…</span>}
        </div>
      </div>)}
    </div>
    <div className="border-t border-border p-4">
      <div className="mb-2 flex items-center gap-2 text-xs">
        <label className="font-medium">Analyse
          <select aria-label="Mode d’analyse" value={mode} disabled={busy}
            onChange={e=>setMode(e.target.value==="qwen"?"qwen":"auto")}
            className="ml-2 rounded-lg border border-border bg-white px-2 py-1">
            <option value="auto">Auto</option>
            <option value="qwen">{ai ? aiLabel(ai) : "IA"}</option>
          </select>
        </label>
        <span className="text-muted">{mode==="auto"?(ai?ai.name:"IA")+" si nécessaire":"Priorité à "+aiLabel(ai)}</span>
        {ai?.hosted && ai.limit !== null && <span className="ml-auto text-muted">{ai.full ? "IA au complet pour aujourd’hui" : ai.used + " / " + ai.limit + " appels IA aujourd’hui"}</span>}
      </div>
      {previous&&<div className="mb-2 break-words rounded-lg bg-gray-50 px-3 py-2 text-xs text-gray-700">
        <b>Contexte · {previous.worksheet}</b><br/>{previous.label}
      </div>}
      <div className="mb-3 flex flex-wrap gap-2">{[...new Set(prompts)].slice(0,3).map(q =>
        <button key={q} type="button" disabled={busy} onClick={() => void send(q)}
          className="max-w-full break-words rounded-xl bg-primary-light px-3 py-2 text-xs text-primary">{q}</button>)}</div>
      {focused?.focus && <p className="mb-2 text-xs font-medium text-primary">
        Fiche active · {focused.focus.sheet} · ligne {focused.focus.row}
      </p>}
      <form className="flex items-center gap-2 rounded-xl border border-gray-300 p-2 focus-within:ring-2 focus-within:ring-emerald-100"
        onSubmit={e=>{e.preventDefault(); void send(input);}}>
        <textarea ref={field} rows={2} className="min-w-0 flex-1 resize-none px-2 py-1 outline-none"
          aria-label="Message à SheetForge" placeholder="Pose une question ou précise ta demande…"
          value={input} onChange={e=>setInput(e.target.value)} maxLength={2000}
          onKeyDown={e=>{if(e.key==="Enter" && !e.shiftKey && !e.nativeEvent.isComposing){
            e.preventDefault(); void send(input);
          }}}/>
        <button disabled={busy || !input.trim()} aria-label="Envoyer" type="submit"
          className="rounded-xl bg-primary p-3 text-white disabled:opacity-40"><Send size={20}/></button>
      </form>
    <p className="mt-2 text-xs text-muted">Lecture seule · Les références renvoient aux lignes Excel. {privacyNotice(ai)}</p>
    </div>
  </>;
}

function WorkbookChat({file,sheets,headerRow}: Props) {
  const [version,setVersion] = useState(0);
  if (!sheets.length) return null;
  return <section className="flex h-[min(76dvh,760px)] min-h-[480px] flex-col overflow-hidden rounded-2xl border border-border bg-white shadow-sm lg:h-[calc(100dvh-128px)]">
    <header className="flex flex-wrap items-center justify-between gap-3 border-b border-border p-4">
      <h2 className="flex items-center gap-2 text-xl font-bold text-heading"><MessageSquare className="text-primary" size={23}/>Assistant de données</h2>
      <div className="flex flex-wrap items-center gap-3">
        <span className="rounded-full bg-primary-light px-3 py-1 text-xs font-medium text-primary">Tout le classeur</span>
        <button type="button" className="flex items-center gap-2 text-sm font-semibold text-primary"
          onClick={()=>setVersion(v=>v+1)}><RotateCcw size={16}/>Recommencer</button>
      </div>
    </header>
    <Conversation key={JSON.stringify([version,headerRow])} file={file} sheets={sheets} headerRow={headerRow}/>
  </section>;
}

export default function DataQuestions(props: Props) {
  const [lastFile,setLastFile] = useState(props.file);
  const [version,setVersion] = useState(0);
  if (lastFile !== props.file) {
    setLastFile(props.file);
    setVersion(version + 1);
  }
  return <WorkbookChat key={version} {...props}/>;
}
