import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { ArrowDown, ArrowUp, Check, Copy, CornerDownRight, Menu, MessageSquare, Pencil, RotateCcw, Square, SquarePen } from "lucide-react";
import type { SheetProfile } from "../../types/workbook";
import { upload } from "../../services/api";
import { inspect, type Business } from "../../services/discovery";
import { aiLabel, modelLabel, privacyNotice, useAI } from "../../hooks/useAI";
import { Bars } from "../../generated/charts";
import "./chat.css";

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
/** While `waiting` is set, the workbook is being refreshed and nothing can be sent. */
type Props = {file: File; sheets: SheetProfile[]; headerRow?: number; waiting?: string};
/** `file` is the workbook the answer was computed on: a follow-up only makes sense on the same one. */
type Turn = {question: string; file: File; answer?: Answer; error?: string};
type Talk = {id: number; turns: Turn[]};
const numbers = new Intl.NumberFormat("fr-FR", {maximumSignificantDigits: 12});
const fmt = (n: number | null) => n === null ? "indisponible" : numbers.format(n);

function Table({data: {plan, rows, groups}}: {data: Answer}) {
  return <>
    <div className="ui-table" style={{maxHeight: 280}}>
      <table>
        <thead><tr><th>{plan.group_by}</th><th className="num">Résultat</th><th className="num">Lignes</th><th className="num">Valeurs absentes</th></tr></thead>
        <tbody>{rows.map((r,i) => <tr key={i}>
          <td>{r.group ?? "(vide)"}</td><td className="num">{fmt(r.result)}</td><td className="num">{r.rows}</td><td className="num">{r.missing}</td></tr>)}</tbody>
      </table>
    </div>
    {rows.length < groups && <p>{rows.length} groupes affichés sur {groups}.</p>}
  </>;
}

function Chart({rows}: Answer) {
  return <Bars items={rows.slice(0,12).map(r => ({name: String(r.group ?? "(vide)"), value: r.result, note: r.rows + " lignes"}))}/>;
}

/** The written answer first, then the verified figures it relies on. */
function Reply({data}: {data: Answer}) {
  return <>
    {data.text!.split(/\n+/).map((p,i) => <p key={i}>{p}</p>)}
    {data.kind !== "talk" && <>
      {!data.overview && data.plan.group_by && data.rows.length > 1 && <Chart {...data}/>}
      <details><summary>Voir les chiffres vérifiés et le calcul</summary><Result data={data} detail/></details>
    </>}
  </>;
}

function settings({plan, months}: NonNullable<Answer["study"]>) {
  const where = Object.entries(plan.where ?? {}).map(([k,v]) => k + " = " + v);
  return [plan.measure && "Mesure · " + plan.measure, plan.group && "Regroupement · " + plan.group,
    months?.length ? "Période · " + months.join(" à ") : "", "Filtres · " + (where.join(", ") || "aucun")].filter(Boolean) as string[];
}

const LABELS: Record<string,string> = {
  sum: "La somme de ", avg: "La moyenne de ", min: "Le minimum de ", max: "Le maximum de ",
  distinct: "Le nombre de valeurs distinctes dans ", missing: "Le nombre de valeurs absentes dans ",
};

function Result({data, detail}: {data: Answer; detail?: boolean}) {
  if (data.overview) return <>
    {data.overview.length === 1 ? <p>{data.overview[0]}</p> : <ul>{data.overview.map((line,i) => <li key={i}>{line}</li>)}</ul>}
    {data.requires_human_review && <p><strong>C’est à toi de décider. Rien n’a été modifié.</strong></p>}
    {data.study && <details><summary>Voir les réglages du calcul</summary>{settings(data.study).map(line => <p key={line}>{line}</p>)}</details>}
  </>;
  const {plan, rows, matched} = data;
  const filter = plan.filter_column ? " pour " + plan.filter_column + " " + plan.comparison + " " + plan.value : "";
  return <>
    {data.commentary?.map((line,i) => <p key={i}>{line}</p>)}
    {data.commentary && data.reading_origin && <p className="ui-soft">{data.reading_origin}</p>}
    {data.insight && <p>{data.insight}</p>}
    {plan.group_by ? detail ? <Table data={data}/> : <>
      <p><strong>{data.label}</strong></p>
      {rows.length > 1 && <Chart {...data}/>}
      <details open={rows.length === 1}><summary>Voir le tableau</summary><Table data={data}/></details>
    </> : data.status_count ? null : <p>
      {plan.operation === "count" ? "Le nombre de lignes" : (LABELS[plan.operation] ?? "Le résultat pour ") + "« " + plan.column + " »"}{filter}
      <strong className="big">{fmt(rows[0].result)}</strong>
      {rows[0].missing > 0 && plan.operation !== "missing" && <span className="ui-soft">{rows[0].missing} valeurs absentes exclues du calcul.</span>}
    </p>}
    <details open={detail}><summary>Vérifier le calcul · {data.worksheet} · {fmt(matched)} / {fmt(data.total)} lignes</summary>
      <p>{data.label}</p>
      {data.sources?.map(s => <p key={s}>{s}</p>)}
    </details>
  </>;
}

/** What « Copier » puts in the clipboard. */
function plain(a: Answer): string {
  const own = a.text ?? (a.overview ? a.overview.join("\n") : [...(a.commentary ?? []), a.insight ?? "", a.label,
    ...a.rows.map(r => (a.plan.group_by ? (r.group ?? "(vide)") + " : " : "") + fmt(r.result))].filter(Boolean).join("\n"));
  return [own, ...(a.text ? [] : a.additional ?? []).map(plain)].join("\n\n");
}

/** Last computed answers on this workbook, for « et la moyenne ? ». */
function context(turns: Turn[], file: File) {
  const focused = [...turns].reverse().find(t => t.answer && t.file === file && !["clarify","talk","meaning"].includes(t.answer.kind ?? ""))?.answer;
  const last = focused?.plan ? focused : undefined;
  return {focused, previous: last?.study || last?.additional || last?.focus ? undefined : last};
}

function fieldsFor(question: string, mode: string, {focused, previous}: ReturnType<typeof context>) {
  const fields: Record<string,string> = {message: question, mode, conversation: "true", interactive: "true", discovery_mode: "hybrid"};
  if (focused?.study) {
    fields.previous_study = JSON.stringify(focused.study);
    fields.context_id = focused.context_id;
  }
  if (focused?.focus) {
    fields.focus = JSON.stringify(focused.focus);
    fields.context_id = focused.context_id;
  }
  if (previous) {
    fields.previous_plan = JSON.stringify({...previous.plan, source_sheet: previous.plan.source_sheet || previous.worksheet});
    fields.context_id = previous.context_id;
    if (previous.baseline_filter) fields.baseline_filter = JSON.stringify(previous.baseline_filter);
  }
  return fields;
}

function ideasFor(turns: Turn[], file: File, business: Business | null) {
  const {previous} = context(turns, file);
  const ideas = ["Résume ce classeur", "Que représente une ligne ?", "Explore les relations"];
  if (previous?.plan) {
    const {plan} = previous;
    if (["min","max","avg","sum"].includes(plan.operation) && plan.column) ideas.unshift(plan.operation === "avg" ? "Et la somme ?" : "Et la moyenne ?");
    if (plan.filter_column || plan.filters?.length || previous.label.includes(" = ")) ideas.unshift("Sans filtre");
    if (plan.group_by && previous.groups > 3) ideas.unshift("Top 3");
    if (["sum","avg","min","max","count","distinct","missing"].includes(plan.operation)) ideas.unshift("Explique ce résultat");
    if (plan.group_by && plan.operation === "sum") ideas.unshift("Explique cet écart");
    if (plan.filters?.some(c => c.column.startsWith("Mois · "))) ideas.unshift("Tous les mois");
  }
  // Follow-ups written for the last answer, or first ideas drawn from the workbook.
  const written = turns.length ? turns[turns.length-1].answer?.questions : business?.questions;
  const asked = new Set(turns.map(t => t.question));
  return [...new Set([...(written ?? []), ...ideas])].filter(q => !asked.has(q)).slice(0, turns.length ? 3 : 4);
}

export default function DataQuestions({file, sheets, headerRow, waiting}: Props) {
  const [talks,setTalks] = useState<Talk[]>([{id: 0, turns: []}]);
  const [current,setCurrent] = useState(0);
  const [busy,setBusy] = useState(false);
  const [input,setInput] = useState("");
  const [mode,setMode] = useState<"auto"|"qwen">("auto");
  const [side,setSide] = useState(false);
  const [away,setAway] = useState(false);
  const [copied,setCopied] = useState<number>();
  const [edit,setEdit] = useState<{at:number;text:string}>();
  const [business,setBusiness] = useState<Business|null>(null);
  const ai = useAI(busy);
  const remote = !!ai?.hosted;
  const log = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const request = useRef<AbortController>(undefined);
  const {turns} = talks.find(t => t.id === current)!;
  const blocked = busy || !!waiting;

  useEffect(() => {
    if (!remote || waiting) return;
    let live = true;
    // The reading is optional here: questions work without it.
    inspect(file,headerRow).then(p => {if (live) setBusiness(p.business)}).catch(() => {});
    return () => {live = false};
  }, [file, headerRow, remote, waiting]);
  useEffect(() => () => request.current?.abort(), []);
  // Each new question goes to the top of the screen, with its answer below.
  useEffect(() => {
    const last = log.current?.querySelector<HTMLElement>(".chat-turn:last-child");
    if (last) log.current!.scrollTo({top: last.offsetTop});
  }, [turns.length, current]);
  useEffect(() => {
    const node = field.current;
    if (!node) return;
    node.style.height = "auto";
    node.style.height = Math.min(node.scrollHeight, 200) + "px";
  }, [input]);

  function write(id: number, next: Turn[]) {
    setTalks(all => all.map(t => t.id === id ? {...t, turns: next} : t));
  }
  /** `before` holds the exchanges kept above the question: fewer than `turns` when one is replayed or rewritten. */
  async function send(text: string, before = turns) {
    const question = text.trim();
    if (!question || blocked) return;
    const id = current, stop = new AbortController();
    request.current = stop;
    write(id, [...before, {question, file}]);
    setBusy(true);
    setEdit(undefined);
    let turn: Turn;
    try {
      const answer = await upload<Answer>("/api/agent/query", file, headerRow, fieldsFor(question, mode, context(before, file)), 270000, stop.signal);
      if (!answer.context_id || (!answer.overview && !answer.rows?.length)) throw new Error("La réponse est incomplète. Repose ta question.");
      turn = {question, file, answer};
    } catch (e) {
      turn = {question, file, error: e instanceof Error ? e.message : "Réponse indisponible."};
    }
    write(id, [...before, turn]);
    setBusy(false);
  }
  function submit() {
    if (!input.trim() || blocked) return;
    void send(input);
    setInput("");
  }
  function show(id: number) {
    setCurrent(id);
    setSide(false);
    setEdit(undefined);
  }
  function fresh() {
    const empty = talks.find(t => !t.turns.length);
    const id = empty?.id ?? Math.max(...talks.map(t => t.id)) + 1;
    if (!empty) setTalks([{id, turns: []}, ...talks]);
    show(id);
    field.current?.focus();
  }
  async function copy(i: number, answer: Answer) {
    try {
      await navigator.clipboard.writeText(plain(answer));
      setCopied(i);
      setTimeout(() => setCopied(undefined), 1800);
    } catch { /* The text can still be selected by hand. */ }
  }
  // On a phone, Enter adds a line and the round button sends.
  function enter(e: KeyboardEvent, action: () => void) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && !matchMedia("(pointer:coarse)").matches) {
      e.preventDefault();
      action();
    }
  }

  if (!sheets.length) return null;
  const {focused, previous} = context(turns, file);
  const chip = focused?.focus ? "Fiche active · " + focused.focus.sheet + " · ligne " + focused.focus.row : previous && previous.worksheet + " · " + previous.label;
  const ideas = ideasFor(turns, file, business);
  const named = talks.filter(t => t.turns.length);
  return <section className="ui chat" aria-label="Assistant de données">
    <div className={"chat-side" + (side ? " open" : "")}>
      <button type="button" onClick={fresh}><SquarePen size={18}/><span>Nouvelle discussion</span></button>
      {named.length > 0 && <p>Discussions de cette visite</p>}
      {named.map(t => <button key={t.id} type="button" aria-current={t.id === current} title={t.turns[0].question} onClick={() => show(t.id)}>
        <MessageSquare size={16}/><span>{t.turns[0].question}</span></button>)}
    </div>
    <div className="chat-veil" onClick={() => setSide(false)}/>
    <div className={"chat-main" + (turns.length ? "" : " empty")}>
      <header className="chat-top">
        <button type="button" className="ui-btn plain icon chat-menu" aria-label="Voir les discussions" aria-expanded={side} onClick={() => setSide(true)}><Menu size={20}/></button>
        <select aria-label="Mode d’analyse" value={mode} disabled={busy} title={mode === "auto" ? "L’IA intervient si nécessaire" : "Priorité à " + aiLabel(ai)}
          onChange={e => setMode(e.target.value === "qwen" ? "qwen" : "auto")}>
          <option value="auto">Assistant · Auto</option>
          <option value="qwen">Assistant · {ai ? aiLabel(ai) : "IA"}</option>
        </select>
        <button type="button" className="ui-btn plain icon chat-menu push" aria-label="Nouvelle discussion" onClick={fresh}><SquarePen size={19}/></button>
      </header>
      <div className="chat-log" role="log" aria-label="Échanges avec SheetForge" aria-live="polite" ref={log}
        onScroll={e => {const n = e.currentTarget; setAway(n.scrollHeight - n.scrollTop - n.clientHeight > 160)}}>
        <div className="chat-col">
          {!turns.length && <div className="chat-hello">
            <h2>Que veux-tu savoir ?</h2>
            <p>{business ? business.description : "Pose ta question avec tes mots. Je cherche dans " + (sheets.length === 1 ? "la feuille" : "les " + sheets.length + " feuilles") + " de ton classeur et je vérifie chaque chiffre."}</p>
          </div>}
          {turns.map((turn,i) => {
            const last = i === turns.length-1, {answer} = turn, done = answer || turn.error, above = turns.slice(0,i);
            return <article className="chat-turn" key={i}>
              <div className="chat-ask">
                {edit?.at === i ? <form className="chat-edit" onSubmit={e => {e.preventDefault(); void send(edit.text, above);}}>
                  <textarea autoFocus aria-label="Modifier la question" maxLength={2000} value={edit.text} onChange={e => setEdit({at: i, text: e.target.value})}
                    onKeyDown={e => enter(e, () => void send(edit.text, above))}/>
                  <div className="ui-row" style={{justifyContent: "flex-end"}}>
                    <button type="button" className="ui-btn" onClick={() => setEdit(undefined)}>Annuler</button>
                    <button className="ui-btn primary" disabled={blocked || !edit.text.trim()}>Envoyer</button>
                  </div>
                </form> : <>
                  <p>{turn.question}</p>
                  <div className="chat-tools"><button type="button" disabled={blocked} title="Modifier la question. Les échanges suivants seront remplacés." aria-label="Modifier la question"
                    onClick={() => setEdit({at: i, text: turn.question})}><Pencil size={16}/></button></div>
                </>}
              </div>
              {answer ? <div className={"chat-answer" + (last ? " chat-in" : "")}>
                {answer.text ? <Reply data={answer}/> : <Result data={answer}/>}
                {answer.additional?.map((extra,j) => <Result key={j} data={extra}/>)}
                {answer.ai_notice && <p className="ui-soft">{answer.ai_notice}</p>}
              </div> : turn.error ? <p role="alert" className="ui-alert">{turn.error}</p>
                : <p className="chat-wait" role="status"><i/>Je lis tes données et je vérifie les chiffres…</p>}
              {done && <div className="chat-tools">
                {answer && <button type="button" title="Copier" aria-label="Copier la réponse" onClick={() => void copy(i, answer)}>{copied === i ? <Check size={16}/> : <Copy size={16}/>}</button>}
                {last && <button type="button" disabled={blocked} title="Relancer la question" aria-label="Relancer la question" onClick={() => void send(turn.question, above)}><RotateCcw size={16}/></button>}
                {answer && answer.usage.model && answer.usage.api_calls > 0 && <span className="ui-soft" style={{alignSelf: "center", marginLeft: 6}}>
                  Avec l’aide de {modelLabel(answer.usage.model)}{answer.usage.duration_ms !== undefined && " · " + (answer.usage.duration_ms/1000).toLocaleString("fr-FR",{maximumFractionDigits:1}) + " s"}</span>}
              </div>}
              {last && done && <div className="chat-next">{(answer?.choices ?? ideas).map(q =>
                <button key={q} type="button" disabled={blocked} onClick={() => void send(q)}>{q}<CornerDownRight size={16}/></button>)}</div>}
            </article>;
          })}
        </div>
      </div>
      <div className="chat-foot"><div className="chat-col">
        {away && turns.length > 0 && <button type="button" className="chat-down" aria-label="Aller à la fin" onClick={() => log.current?.scrollTo({top: log.current.scrollHeight})}><ArrowDown size={18}/></button>}
        <form className="chat-box" onSubmit={e => {e.preventDefault(); submit();}}>
          <textarea ref={field} rows={1} aria-label="Message à SheetForge" placeholder="Pose ta question" maxLength={2000}
            value={input} onChange={e => setInput(e.target.value)} onKeyDown={e => enter(e, submit)}/>
          <div>
            {waiting ? <span className="chat-chip" role="status">{waiting}</span> : chip && <span className="chat-chip" title={"Ta prochaine question peut s’appuyer sur ce calcul. " + chip}>{chip}</span>}
            {busy ? <button type="button" className="chat-send" aria-label="Arrêter la réponse" title="Arrêter" onClick={() => request.current?.abort()}><Square size={14} fill="currentColor"/></button>
              : <button type="submit" className="chat-send" aria-label="Envoyer" disabled={blocked || !input.trim()}><ArrowUp size={20}/></button>}
          </div>
        </form>
        {!turns.length && <div className="chat-ideas">{ideas.map(q => <button key={q} type="button" disabled={blocked} onClick={() => void send(q)}>{q}</button>)}</div>}
        <div className="chat-note">
          Lecture seule, tes données ne changent pas.{ai?.hosted && ai.limit !== null && <> {ai.full ? "IA au complet pour aujourd’hui." : ai.used + " / " + ai.limit + " appels IA aujourd’hui."}</>}{" "}
          {ai?.hosted && <details><summary>Données envoyées à Google</summary><p>{privacyNotice(ai)}</p></details>}
        </div>
      </div></div>
    </div>
  </section>;
}
