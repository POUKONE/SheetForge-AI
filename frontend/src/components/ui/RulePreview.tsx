import type { RuleGroup } from "../../utils/workbookRules";
import {
  ArrowRight,
  Clock3,
  FileSpreadsheet,
} from "lucide-react";

import type {
  AgentResponse,
} from "../../types/agent";


interface RulePreviewProps {
  rule: RuleGroup;
  proposal: AgentResponse | null;
  onReject: () => void;
  loading: boolean;
}


function RulePreview({
  rule,
  proposal,
  onReject,
  loading,
}: RulePreviewProps) {

  const preview = proposal?.simulation;
  return (
    <section
      className="
        flex min-h-[400px] flex-col
        rounded-2xl border border-border
        bg-white p-6 shadow-sm
      "
    >
      <div
        className="
          mb-6 flex flex-wrap items-center
          justify-between gap-3
          border-b border-border pb-5
        "
      >
        <h2 className="text-2xl font-bold">
          Aperçu de la règle
        </h2>

        {proposal && (
          <span
            className="
              flex items-center gap-2
              rounded-full bg-amber-50
              px-3 py-2 text-sm font-medium
              text-amber-700
            "
          >
            <Clock3 size={17} />
            En attente de validation
          </span>
        )}
      </div>


      <div className="mb-6 flex items-center gap-2">

        <FileSpreadsheet
          size={21}
          className="text-primary"
        />

        <span className="text-sm text-muted">
          Source · {rule.source}
        </span>

      </div>


      <div
        className="
          grid grid-cols-1 items-center
          gap-4 md:grid-cols-[1fr_auto_1fr]
        "
      >
        <div className="rounded-xl bg-gray-100 p-5">

          <p className="mb-3 text-sm text-muted">
            Règle actuelle
          </p>

          <code className="text-xl font-semibold">
            {rule.input} {rule.operator} {rule.threshold}
          </code>

        </div>


        <ArrowRight
          size={28}
          className="text-muted"
        />


        <div
          className="
            rounded-xl bg-primary-light p-5
          "
        >
          <p className="mb-3 text-sm text-primary">
            Règle proposée
          </p>

          <code
            className="
              text-xl font-semibold text-primary
            "
          >
            {proposal ? (
              <>
                {rule.input} {rule.operator} {proposal.proposed_threshold}
              </>
            ) : (
              "Aucun changement"
            )}
          </code>

        </div>
      </div>


      <div className="mt-8 flex-1">

        <h3 className="mb-3 text-lg font-semibold">
          Effet sur les données
        </h3>

        {preview ? (
          <div className="space-y-3">
            <p className="text-xl font-semibold">{rule.true_value} · {preview.summary.before_count} → {preview.summary.after_count}</p>
            <p>{preview.summary.affected_rows} lignes impactées sur {preview.summary.processed_rows} analysées.</p>
            {preview.summary.skipped_rows > 0 && <p className="text-amber-800">
              Simulation partielle · {preview.summary.skipped_rows} lignes exclues.
            </p>}
            {preview.changes.length > 0 && <details>
              <summary className="cursor-pointer text-primary">Exemples de changements (10 maximum)</summary>
              {preview.changes.slice(0, 10).map(c => <p key={c.target_cell}>
                {c.target_cell} · {c.before} → {c.after}
              </p>)}
            </details>}
            <p className="text-sm text-muted">Simulation uniquement. Le fichier reste inchangé.</p>
          </div>
        ) : <p className="leading-relaxed text-muted">
          Propose un seuil dans l’assistant de règles pour voir son effet sur « {rule.output} ».
        </p>}

      </div>


      <div
        className="
          mt-8 flex flex-wrap justify-end
          gap-3 border-t border-border pt-5
        "
      >
        <button
          type="button"
          disabled={!proposal || loading}
          onClick={onReject}
          className="
            rounded-xl border border-gray-300
            px-5 py-3 font-semibold
            transition-colors hover:bg-gray-50
          "
        >
          Refuser le changement
        </button>

        <button
          type="button"
          disabled
          title="Validation et génération à venir"
          className="
            flex items-center gap-2 rounded-xl
            bg-primary px-5 py-3
            font-semibold text-white
          "
        >
          Valider et créer
          <ArrowRight size={19} />
        </button>

      </div>

    </section>
  );
}

export default RulePreview;
