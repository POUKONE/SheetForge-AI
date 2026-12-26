import Builder from "../generated/Builder";
import DataQuestions from "../components/ui/DataQuestions";
import { useMemo, useState } from "react";
import { workbookRules, type RuleGroup } from "../utils/workbookRules";
import {
  ArrowLeft,
  FileSpreadsheet,
  Database,
  Table2,
  Calculator,
  AlertTriangle,
  Network,
} from "lucide-react";

import AIBuilder from "../components/ui/AIBuilder";

import RulePreview from "../components/ui/RulePreview";

import {
  useBusinessAgent,
} from "../hooks/useBusinessAgent";

import type {
  WorkbookAnalysis,
} from "../types/workbook";


// Codes renvoyés par le serveur, affichés en français.
const DATA_TYPES: Record<string, string> = {
  empty: "vide", formula: "formule", boolean: "vrai ou faux", integer: "nombre entier",
  float: "nombre décimal", datetime: "date", text: "texte", mixed: "types mélangés",
};
const FORMULA_CATEGORIES: Record<string, string> = {
  conditional: "condition", aggregation: "agrégation", lookup: "recherche", logical: "logique",
  date: "date", text: "texte", arithmetic: "calcul", unknown: "autre",
};

type ReviewPageProps = {
  analysis: WorkbookAnalysis;
  file: File;
  headerRow?: number;
  onBack: () => void;
};

function RuleAgent({ file, rule, headerRow }: {
  file: File;
  rule: RuleGroup;
  headerRow?: number;
}) {
  const agent = useBusinessAgent(file, rule, headerRow);

  return (
    <div className="mt-8">

      <div
        className="
          grid grid-cols-1 gap-6
          2xl:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]
        "
      >
        <AIBuilder
          messages={agent.messages}
          loading={agent.loading}
          error={agent.error}
          onSend={agent.sendMessage}
        />

        <RulePreview
          rule={rule}
          proposal={agent.proposal}
          onReject={agent.rejectProposal}
          loading={agent.loading}
        />
      </div>

      <div
        className="
          mt-4 flex flex-wrap gap-6
          text-xs text-muted
        "
      >
        <span>Modèle · {agent.model || "en attente"}</span>

        <span>
          Appels à l’IA · {agent.apiCalls}
        </span>

        <span>
          Tokens utilisés · {agent.totalTokens}
        </span>
      </div>

    </div>
  );
}


function ReviewPage({
  analysis, file, headerRow,
  onBack,
}: ReviewPageProps) {

  const groups = useMemo(() => workbookRules(analysis), [analysis]);
  const [picked, setPicked] = useState("");
  const truncated = analysis.formula_analysis.details_truncated;
  const selected = groups.length === 1 && !truncated ? groups[0] : groups.find(r => r.source === picked);
  const edits = Object.entries(analysis.data_profile.import_report ?? {}).flatMap(
    ([sheet, data]) => data.header_edits.map(e =>
      sheet + " · " + e.column + " : " + (e.original || "(vide)") + " → " + e.assigned)
  );

  const { summary } = analysis;

  const metrics = [
    {
      label: "Feuilles",
      value: summary.total_sheets,
      icon: FileSpreadsheet,
    },
    {
      label: "Lignes",
      value: summary.total_rows,
      icon: Database,
    },
    {
      label: "Colonnes",
      value: summary.total_columns,
      icon: Table2,
    },
    {
      label: "Formules",
      value: summary.total_formulas,
      icon: Calculator,
    },
    {
      label: "Relations",
      value: summary.total_relationships,
      icon: Network,
    },
    {
      label: "Cellules vides",
      value: summary.total_missing_cells,
      icon: AlertTriangle,
    },
  ];


  return (
    <main className="mx-auto grid max-w-[1800px] grid-cols-1 items-start gap-6 px-4 py-6 lg:grid-cols-[minmax(360px,35%)_minmax(0,1fr)] lg:px-7">
      <aside aria-label="Assistant de données" className="min-w-0 lg:sticky lg:top-5">
        <DataQuestions file={file} sheets={analysis.data_profile.sheets} headerRow={headerRow} />
      </aside>
      <div className="min-w-0">

      <button
        onClick={onBack}
        className="
          mb-8 flex items-center gap-2
          font-medium text-muted hover:text-primary
        "
      >
        <ArrowLeft size={20} />
        Retour à la préparation
      </button>

      <div className="mb-10">
        <h1
          className="
            text-4xl font-extrabold
            tracking-tight text-heading
          "
        >
          Analyse du classeur
        </h1>

        <div className="mt-4 flex items-center gap-3">
          <FileSpreadsheet
            size={24}
            className="text-primary"
          />

          <span className="break-all text-lg text-muted">
            {analysis.filename}
          </span>
        </div>
      </div>

      <Builder file={file} headerRow={headerRow}/>
      {/* Indicateurs */}

      <section
        className="
          grid grid-cols-2 gap-4
          md:grid-cols-3 2xl:grid-cols-6
        "
      >
        {metrics.map((metric) => {

          const Icon = metric.icon;

          return (
            <article
              key={metric.label}
              className="
                rounded-2xl border border-border
                bg-white p-5 shadow-sm
              "
            >
              <Icon
                size={25}
                className="mb-4 text-primary"
              />

              <p className="text-sm text-muted">
                {metric.label}
              </p>

              <h2 className="mt-2 text-3xl font-bold">
                {metric.value.toLocaleString("fr-FR")}
              </h2>
            </article>
          );
        })}
      </section>


      {/* AI Business Agent */}

      {edits.length > 0 && (
        <details className="mt-5 rounded-xl border border-border bg-white p-4">
          <summary className="cursor-pointer">En-têtes ajustés à vérifier ({edits.length})</summary>
          {edits.map(item => <p key={item} className="mt-2 text-sm">{item}</p>)}
        </details>
      )}
      {truncated && <p className="mt-5 text-amber-800">
        Aperçu limité aux 10 000 premières formules. Certaines règles peuvent manquer.
      </p>}
      {(groups.length > 1 || (groups.length === 1 && truncated)) && (
        <label className="mt-6 block font-semibold">
          Choisir une règle ({groups.length})
          <select className="mt-2 w-full rounded-xl border border-border bg-white p-3"
            value={picked} onChange={event => setPicked(event.target.value)}>
            <option value="">Sélectionner la règle à examiner</option>
            {groups.map(r => <option key={r.source} value={r.source}>
              {r.source} · {r.input} {r.operator} {r.threshold} → {r.output} · {r.true_value} / {r.false_value} ({r.count})
            </option>)}
          </select>
        </label>
      )}
      {selected && (
        <details className="mt-6 rounded-xl border border-border bg-white p-4">
          <summary className="cursor-pointer font-semibold text-primary">
            Simuler un changement de règle · {selected.input} {selected.operator} {selected.threshold}
          </summary>
          <RuleAgent key={selected.source} rule={selected} file={file} headerRow={headerRow} />
        </details>
      )}
      {!groups.length && (
        <div className="mt-8 rounded-xl border border-border bg-white p-5">
          <h2 className="font-bold">{summary.total_formulas === 0
            ? "Ce classeur contient des données sans formule."
            : "Aucune règle de seuil simulable dans les formules examinées."}</h2>
          <p className="mt-2 text-muted">Le profil des feuilles reste disponible. La simulation accepte une formule
            IF ou SI comparant une cellule de la même ligne à un nombre avec deux résultats texte.</p>
          {analysis.data_profile.sheets.map(sheet => (
            <details key={sheet.sheet_name} className="mt-3">
              <summary className="cursor-pointer">{sheet.sheet_name} · Voir les colonnes</summary>
              {sheet.columns.map(c => <p key={c.column_name}>{c.column_name} · {DATA_TYPES[c.data_type] ?? c.data_type} · {c.missing_values} valeurs manquantes</p>)}
            </details>
          ))}
        </div>
      )}

      {/* Analyse des feuilles */}

      <section
        className="
          mt-8 rounded-2xl border
          border-border bg-white p-6
        "
      >
        <h2 className="mb-6 text-2xl font-bold">
          Feuilles détectées
        </h2>

        <div className="overflow-x-auto">
          <table className="w-full text-left">

            <thead>
              <tr className="bg-gray-50 text-sm text-muted">
                <th className="p-4">Feuille</th>
                <th className="p-4">Lignes</th>
                <th className="p-4">Colonnes</th>
                <th className="p-4">Cellules vides</th>
                <th className="p-4">Doublons</th>
                <th className="p-4">Remplissage</th>
              </tr>
            </thead>

            <tbody>
              {analysis.data_profile.sheets.map((sheet) => (
                <tr
                  key={sheet.sheet_name}
                  className="
                    border-b border-border
                    transition-colors hover:bg-gray-50
                  "
                >
                  <td className="p-4 font-semibold">
                    {sheet.sheet_name}
                  </td>

                  <td className="p-4">
                    {sheet.total_rows}
                  </td>

                  <td className="p-4">
                    {sheet.total_columns}
                  </td>

                  <td className="p-4">
                    {sheet.missing_cells}
                  </td>

                  <td className="p-4">
                    {sheet.duplicate_rows}
                  </td>

                  <td className="p-4">
                    <span
                      className="
                        rounded-full bg-primary-light
                        px-3 py-1 font-semibold text-primary
                      "
                    >
                      {sheet.completeness_percentage.toLocaleString("fr-FR")} %
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>

          </table>
        </div>
      </section>

      {/* Formules détectées */}

      <section
        className="
          mt-8 rounded-2xl border
          border-border bg-white p-6
        "
      >
        <h2 className="mb-5 text-2xl font-bold">
          Formules détectées
        </h2>

        {summary.total_formulas === 0 && (
          <p className="text-muted">
            Aucune formule détectée.
          </p>
        )}

        {analysis.formula_analysis.formulas
          .slice(0, 10)
          .map((formula) => (
            <div
              key={formula.source}
              className="
                mb-3 rounded-xl
                border border-border p-4
              "
            >
              <div className="flex flex-wrap justify-between gap-2">
                <span className="font-semibold">
                  {formula.source}
                </span>

                <span className="text-sm text-primary">
                  {FORMULA_CATEGORIES[formula.category] ?? formula.category}
                </span>
              </div>

              <code
                className="
                  mt-3 block overflow-x-auto
                  rounded-lg bg-gray-50 p-3
                "
              >
                {formula.formula ?? "Formule non prise en charge"}
              </code>
            </div>
          ))}

        {summary.total_formulas > 10 && (
          <p className="text-sm text-muted">
            10 formules affichées sur {summary.total_formulas.toLocaleString("fr-FR")}.
          </p>
        )}
      </section>

      {/* Relations détectées */}

      <section
        className="
          mt-8 rounded-2xl border
          border-border bg-white p-6
        "
      >
        <h2 className="mb-5 text-2xl font-bold">
          Relations suggérées
        </h2>

        {summary.total_relationships === 0 && (
          <p className="text-muted">
            Aucune relation détectée.
          </p>
        )}

        {analysis.relationship_analysis.relationships.map(
          (relation, index) => (
            <div
              key={index}
              className="
                mb-4 rounded-xl border
                border-border p-5
              "
            >
              <div className="flex flex-wrap items-center gap-4">

                <span className="font-semibold">
                  {relation.source_table}.
                  {relation.source_column}
                </span>

                <span className="text-primary">
                  →
                </span>

                <span className="font-semibold">
                  {relation.target_table}.
                  {relation.target_column}
                </span>

              </div>

              <p className="mt-3 text-sm text-muted">
                Correspondance · {relation.match_percentage.toLocaleString("fr-FR")} %
              </p>

              <p className="mt-2 text-sm text-muted">
                Lignes sans correspondance · {relation.orphan_count}
              </p>

              <span
                className="
                  mt-3 inline-block rounded-full
                  bg-amber-50 px-3 py-1
                  text-sm font-medium text-amber-700
                "
              >
                À vérifier
              </span>
            </div>
          )
        )}
      </section>

      </div>
    </main>
  );
}

export default ReviewPage;
