import { useEffect, useRef, useState } from "react";
import { MessageSquare, Send, RotateCcw, LoaderCircle } from "lucide-react";
import type { SheetProfile } from "../../types/workbook";
import { upload } from "../../services/api";

type Answer = {
  overview?: string[];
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
  plan: {operation: string; column: string | null; group_by: string | null;
    order: string; filter_column: string | null; comparison: string | null; value: string | number | null};
  rows: {group: string | number | null; result: number | null; rows: number; missing: number}[];
};
type Props = {file: File; sheets: SheetProfile[]; headerRow?: number};
type Turn = {question: string; answer?: Answer; error?: string};
const numbers = new Intl.NumberFormat("fr-FR", {maximumSignificantDigits: 12});
const fmt = (n: number | null) => n === null ? "indisponible" : numbers.format(n);

function ResponseBubble({data}: {data: Answer}) {
  if (data.overview) return <>
    <p className="font-semibold">Synthèse · « {data.worksheet} »</p>
    <ul className="mt-2 list-disc space-y-2 pl-4">{data.overview.map((line,i) => <li key={i}>{line}</li>)}</ul>
    <p className="mt-2 text-xs text-muted">Profil local · Aucun appel IA</p>
  </>;
  const {plan, rows, matched, groups} = data;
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
    <p className="mb-2 break-words text-xs font-medium text-muted">{data.label}</p>
    {data.insight && <p className="mb-3 leading-relaxed">{data.insight}</p>}
    {plan.group_by ? <>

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
    </> : data.status_count ? null : <>
      <p>{labels[plan.operation]}{filter} est {rows[0].result === null ? "" : "de "}
        <strong className="text-primary">{fmt(rows[0].result)}</strong>.</p>
      {rows[0].missing > 0 && plan.operation !== "missing" &&
        <p className="text-sm">{rows[0].missing} valeurs absentes exclues du calcul.</p>}
    </>}
    <details className="mt-2 text-xs text-muted">
      <summary className="cursor-pointer">{data.worksheet} · {fmt(matched)} / {fmt(data.total)} lignes · Vérifier le calcul</summary>
      <p className="my-2">{data.label}</p>
        {data.sources?.map(s => <p key={s}>{s}</p>)}
      <p>{data.engine} · {data.usage.api_calls} appel IA · {data.usage.total_tokens ?? "?"} tokens</p>
      <pre className="mt-2 overflow-auto">{JSON.stringify(plan, null, 2)}</pre>
    </details>
  </>;
}

function Conversation({file, sheet, headerRow}: {file: File; sheet: SheetProfile; headerRow?: number}) {
  const [turns,setTurns] = useState<Turn[]>([]);
  const [input,setInput] = useState("");
  const [mode,setMode] = useState<"auto"|"qwen">("auto");
  const [busy,setBusy] = useState(false);
  const log = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const last = [...turns].reverse().find(turn => turn.answer && !turn.answer.overview)?.answer;
  const previous = last?.additional ? undefined : last;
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
    const fields: Record<string,string> = {message:question, worksheet:sheet.sheet_name, mode};
    if (previous) {
      fields.previous_plan = JSON.stringify(previous.plan);
      fields.context_id = previous.context_id;
    }
    try {
      const answer = await upload<Answer>("/api/agent/query", file, headerRow, fields, 270000);
      if (!answer.context_id || (!answer.overview && !answer.rows?.length)) throw new Error("Vérifie la mise à jour de questions.py.");
      setTurns([...turns, {question, answer}]);
    } catch (e) {
      setTurns([...turns, {question, error: e instanceof Error ? e.message : "Réponse indisponible."}]);
    } finally {
      setBusy(false);
      field.current?.focus();
    }
  }

  const numeric = sheet.columns.find(c => ["integer","float"].includes(c.data_type));
  const category = sheet.columns.find(c => c.data_type === "text" && c.unique_values > 1 && c.unique_values <= 50);
  const prompts: string[] = ["Résume ce fichier", "Résume cette feuille"];
  if (numeric && category) prompts.push("Top 3 des " + category.column_name + " par somme de " + numeric.column_name);
  if (numeric) prompts.push("Médiane de " + numeric.column_name);
  if (category) prompts.push("Répartition par " + category.column_name);
  if (!numeric) prompts.push("Valeurs distinctes de " + (category ?? sheet.columns[0]).column_name);
  if (category && numeric) prompts.push("Somme de " + numeric.column_name + " par " + category.column_name);
  if (previous?.plan.column && ["min","max","avg","sum"].includes(previous.plan.operation))
    prompts.unshift(previous.plan.operation === "avg" ? "Et la somme ?" : "Et la moyenne ?");
  if (previous?.plan.group_by && previous.plan.operation === "sum") prompts.unshift("Explique cet écart");
  if (previous?.plan.filter_column || previous?.label.includes(" = ")) prompts.unshift("Sans filtre");
  if (previous?.plan.group_by && previous.groups > 3) prompts.unshift("Top 3");

  return <>
    <div role="log" aria-label="Échanges avec SheetForge" aria-live="polite" ref={log}
      className="min-h-0 flex-1 space-y-4 overflow-y-auto overscroll-contain bg-gray-50 p-4">
      <div className="w-fit max-w-[94%] rounded-2xl rounded-tl-sm border border-border bg-white p-4">
        <p>J’ai trouvé <strong>{fmt(sheet.total_rows)} lignes</strong> dans « {sheet.sheet_name} ».
          Je peux explorer le classeur, comparer des groupes et calculer des indicateurs. Que cherches-tu à comprendre ?</p>
        <details className="mt-2 text-sm text-muted"><summary className="cursor-pointer">Voir les colonnes</summary>
          {sheet.columns.map(c => <p key={c.column_name}>{c.column_name} · {c.data_type}</p>)}
        </details>
      </div>
      {turns.map((turn,i) => <div key={i} className="space-y-3">
        <p className="ml-auto w-fit max-w-[88%] whitespace-pre-wrap break-words rounded-2xl rounded-tr-sm bg-primary px-4 py-3 text-white">
          {turn.question}
        </p>
        <div className="w-fit max-w-[96%] break-words rounded-2xl rounded-tl-sm border border-border bg-white p-4">
          {turn.answer ? <>
            {turn.answer.usage.model && <p className="mb-3 text-xs font-medium text-primary">
              {turn.answer.usage.model} · {turn.answer.usage.api_calls} appel(s) · {turn.answer.usage.total_tokens ?? "?"} tokens
              {turn.answer.usage.duration_ms !== undefined && " · " + (turn.answer.usage.duration_ms/1000).toFixed(1) + " s"}
            </p>}
            <ResponseBubble data={turn.answer}/>
            {turn.answer.additional?.map((extra,i) => <div key={i} className="mt-4 border-t border-border pt-3"><ResponseBubble data={extra}/></div>)}
            {turn.answer.choices?.map(choice => <button key={choice} type="button" disabled={busy}
              onClick={() => send(choice)}
              className="mt-2 block w-full rounded-lg border border-border p-3 text-left text-sm font-medium text-primary hover:bg-gray-50 disabled:opacity-50">{choice}</button>)}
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
            <option value="qwen">Qwen local</option>
          </select>
        </label>
        <span className="text-muted">{mode==="auto"?"Qwen si nécessaire":"Priorité au modèle local"}</span>
      </div>
      <div className="mb-3 flex flex-wrap gap-2">{[...new Set(prompts)].slice(0,2).map(q =>
        <button key={q} type="button" disabled={busy} onClick={() => void send(q)}
          className="max-w-full break-words rounded-xl bg-primary-light px-3 py-2 text-xs text-primary">{q}</button>)}</div>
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
      <p className="mt-2 text-xs text-muted">Lecture seule · Après plusieurs résultats, précise la mesure à reprendre.</p>
    </div>
  </>;
}

function WorkbookChat({file,sheets,headerRow}: Props) {
  const [index,setIndex] = useState(() => {
    const first = sheets.findIndex(s => !/^(tableau[ _]de[ _]bord|dashboard|sommaire)$/i.test(s.sheet_name));
    return Math.max(0, first);
  });
  const [version,setVersion] = useState(0);
  const sheet = sheets[index];
  if (!sheet) return null;
  return <section className="flex h-[min(76dvh,760px)] min-h-[480px] flex-col overflow-hidden rounded-2xl border border-border bg-white shadow-sm lg:h-[calc(100dvh-128px)]">
    <header className="flex flex-wrap items-center justify-between gap-3 border-b border-border p-4">
      <h2 className="flex items-center gap-2 text-xl font-bold text-heading"><MessageSquare className="text-primary" size={23}/>Assistant de données</h2>
      <div className="flex flex-wrap items-center gap-3">
        <select aria-label="Feuille de la discussion" className="max-w-full rounded-xl border border-border p-2"
          value={index} onChange={e=>setIndex(Number(e.target.value))}>
          {sheets.map((s,i)=><option key={s.sheet_name} value={i}>{s.sheet_name}</option>)}
        </select>
        <button type="button" className="flex items-center gap-2 text-sm font-semibold text-primary"
          onClick={()=>setVersion(v=>v+1)}><RotateCcw size={16}/>Recommencer</button>
      </div>
    </header>
    <Conversation key={JSON.stringify([index,version,headerRow])} file={file} sheet={sheet} headerRow={headerRow}/>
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
