import { privacyNotice, useAI } from "../hooks/useAI";
import { useEffect, useRef, useState } from "react";

import {
  AppWindow,
  FileSpreadsheet,
  MessageCircle,
  PackageSearch,
  Store,
  X,
  ArrowRight,
  LoaderCircle,
  AlertCircle,
} from "lucide-react";

import FileUpload from "../components/ui/FileUpload";
import AppPreview from "../generated/AppPreview";
import { DEMO_FILE } from "../generated/demo";
import { call, TABS, type OwnedApp } from "../generated/model";


const STEPS = [
  ["Importe ton classeur", "Ventes, stocks, magasins, produits : les liens entre tes feuilles sont repérés pour toi."],
  ["Choisis ce que tu gardes", "Modules, champs, indicateurs et onglets, avec un aperçu à chaque étape."],
  ["Suis tes magasins", "Tableau de bord, fiches à modifier, analyses et assistant, sur ordinateur comme sur téléphone."],
];

const NEEDS = [
  { Icon: Store, title: "Comparer les magasins", text: "Tes ventes par magasin, par mois et par catégorie, sans refaire de tableau croisé." },
  { Icon: PackageSearch, title: "Repérer les stocks à commander", text: "Tes seuils Excel simples continuent de se calculer quand tu modifies une quantité." },
  { Icon: MessageCircle, title: "Poser une question", text: "« Montant des ventes par ville » : la réponse est calculée à partir de tes données." },
];

// Answered by direct calculation. Checked in backend/tests/test_demo_shops.py.
const QUESTIONS = [
  "Montant des ventes par ville",
  "Somme de Montant pour Bordeaux en novembre 2026",
  "Combien de stocks à commander à Bordeaux ?",
];

type ImportPageProps = {
  onAnalyze: (file: File, headerRow?: number) => Promise<void>;
  loading: boolean;
  error: string;
  onReset: () => void;
  user: string | null | undefined;
};

function ImportPage({
  onAnalyze,
  loading,
  error,
  onReset,
  user,
}: ImportPageProps) {
  const ai = useAI();
  const demo = useRef<HTMLDialogElement>(null);
  const [demoError, setDemoError] = useState("");
  const [fetching, setFetching] = useState(false);
  const demoPath = import.meta.env.BASE_URL + "demo/";
  const workbook = DEMO_FILE;

  async function tryWorkbook() {
    setFetching(true);
    setDemoError("");
    try {
      const response = await fetch(demoPath + workbook);
      if (!response.ok) throw new Error();
      const blob = await response.blob();
      if (await blob.slice(0, 2).text() !== "PK") throw new Error();
      if (!demo.current?.open) return;
      demo.current.close();
      await onAnalyze(new File([blob], workbook, {
        type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      }), 1);
    } catch {
      setDemoError("Le classeur de démonstration n’a pas pu être chargé. Réessaie dans un instant.");
    } finally {
      setFetching(false);
    }
  }

  const [header, setHeader] = useState("");
  const [selectedFile, setSelectedFile] =
    useState<File | null>(null);

  return (
    <main className="mx-auto max-w-[1280px] px-4 pb-20 md:px-8">
    <div className="grid grid-cols-1 items-center gap-10 py-10 lg:min-h-[calc(100dvh-90px)] lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
      {/* Partie gauche */}
      <section className="w-full max-w-[650px]">
        <h1
          className="
            text-4xl font-extrabold
            leading-[1.1] tracking-[-0.035em]
            text-heading
            md:text-5xl
          "
        >
          Suis tous tes magasins, sans refaire tes fichiers Excel.
        </h1>

        <p
          className="
            mb-7 mt-4 text-lg
            leading-relaxed text-muted
          "
        >
          Importe ton classeur de ventes ou de stocks. SheetForge le transforme en application
          pour comparer tes magasins et mettre tes fiches à jour.
        </p>

        {ai?.hosted && <p className="mb-4 text-sm text-muted">{privacyNotice(ai)}</p>}
        <div inert={loading}>
  <FileUpload
    onFileSelect={(file) => {
      setSelectedFile(file);
      onReset();
    }}
  />
</div>

{selectedFile && (
  <label className="mt-4 block text-sm text-muted">
    Ligne des en-têtes · vide pour le mode automatique, 0 sans en-tête
    <input type="text" inputMode="numeric" placeholder="Auto" disabled={loading}
      className="ml-2 w-24 rounded-lg border border-border p-2"
      value={header} onChange={e => {
        if (/^\d{0,7}$/.test(e.target.value)) setHeader(e.target.value);
      }} />
  </label>
)}
{error && (
  <div
    role="alert"
    className="
      mt-5 flex items-center gap-3
      rounded-xl border border-red-200
      bg-red-50 p-4 text-red-700
    "
  >
    <AlertCircle size={22} />
    <span>{error}</span>
  </div>
)}

{selectedFile && (
  <button
    type="button"
    disabled={loading}
    onClick={() => onAnalyze(selectedFile, header === "" ? undefined : Number(header))}
    className="
      mt-6 flex w-full items-center
      justify-center gap-3 rounded-xl
      bg-primary px-6 py-4
      text-lg font-semibold text-white
      transition-all duration-200
      hover:bg-primary-dark
      disabled:opacity-60
    "
  >
    {loading ? (
      <>
        <LoaderCircle
          size={24}
          className="animate-spin"
        />

        Analyse du classeur…
      </>
    ) : (
      <>
        Analyser le classeur
        <ArrowRight size={22} />
      </>
    )}
  </button>
)}

        <button
          type="button"
          disabled={loading || fetching}
          aria-haspopup="dialog"
          onClick={() => {
            setDemoError("");
            demo.current?.showModal();
          }}
          className="
            mt-5 flex cursor-pointer items-center gap-3 hover:text-primary disabled:opacity-60
            text-base font-medium text-heading
          "
        >
          <FileSpreadsheet
            size={24}
            className="text-primary"
          />

          <span className="underline underline-offset-4">
            Essayer avec cinq magasins fictifs
          </span>
        </button>

        <dialog
          ref={demo}
          aria-labelledby="demo-title"
          className="m-auto max-h-[94dvh] w-[94vw] max-w-2xl overflow-auto rounded-3xl bg-white text-heading shadow-2xl backdrop:bg-black/70"
        >
          <header className="flex items-center justify-between gap-3 px-5 py-4">
            <div>
              <h2 id="demo-title" className="text-xl font-bold">Cinq boutiques de décoration</h2>
              <p className="text-sm text-muted">Six mois de ventes · Données fictives</p>
            </div>
            <button type="button" aria-label="Fermer la démonstration" onClick={() => demo.current?.close()}
              className="cursor-pointer rounded-full border border-border p-2 hover:bg-gray-100">
              <X size={20} />
            </button>
          </header>
          <div className="ui border-y border-border px-5 py-5">
            <p>En novembre, les ventes progressent dans quatre magasins sur cinq. Lequel recule, et que manque-t-il en stock ?</p>
            <h3 className="mt-5">À demander à l’assistant</h3>
            <ul className="mt-2 grid gap-2">
              {QUESTIONS.map(q => <li key={q} className="rounded-xl bg-primary-light px-4 py-2 text-primary-dark">{q}</li>)}
            </ul>
          </div>
          <footer className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
            <div className="text-sm">
              <p className="mb-1">4 feuilles · 5 magasins · 12 produits</p>
              <a className="text-primary underline" href={demoPath + workbook} download>Télécharger le classeur</a>
            </div>
            <button type="button" disabled={fetching || loading} onClick={tryWorkbook}
              className="flex cursor-pointer items-center gap-2 rounded-xl bg-primary px-5 py-3 font-semibold text-white hover:bg-primary-dark disabled:opacity-60">
              {fetching ? "Chargement…" : "Ouvrir le classeur"} <ArrowRight size={18} />
            </button>
          </footer>
          {demoError && <p role="alert" className="px-5 pb-4 text-red-700">{demoError}</p>}
        </dialog>
      </section>

      {/* Emplacement de l'illustration 3D */}
      {/* Illustration 3D */}
      <section
        className="
            relative hidden w-full lg:flex
            items-center justify-center
    "
>
      <div
    className="hero-illustration"
    role="img"
    aria-label="Un classeur Excel qui se transforme en application métier"
  />
    </section>
    </div>

      {user && <MyApps key={user} />}

      <section className="ui border-t border-border py-14">
        <h2 className="!text-2xl">Fait pour les commerces à plusieurs magasins</h2>
        <div className="mt-6 grid gap-4 md:grid-cols-3">
          {NEEDS.map(({ Icon, title, text }) => (
            <div key={title} className="ui-card">
              <span className="mb-4 grid h-11 w-11 place-items-center rounded-xl bg-primary-light text-primary"><Icon size={22} /></span>
              <h3>{title}</h3>
              <p className="ui-soft">{text}</p>
            </div>
          ))}
        </div>
        <p className="ui-soft !mt-5">Un autre métier ? SheetForge lit aussi les autres classeurs Excel organisés en colonnes.</p>
      </section>

      <section className="ui grid grid-cols-1 items-center gap-8 border-t border-border py-14 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.5fr)]">
        <div>
          <h2 className="!text-2xl">Une vraie application, pas une feuille de plus</h2>
          <ol className="mt-6 grid gap-5">
            {STEPS.map(([title, text], i) => (
              <li key={title} className="flex gap-4">
                <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-primary-light text-sm font-bold text-primary-dark">{i + 1}</span>
                <div><h3>{title}</h3><p className="ui-soft">{text}</p></div>
              </li>
            ))}
          </ol>
        </div>
        <figure>
          <AppPreview title="Mes magasins" tabs={TABS} modules={[
            { title: "Ventes", count: "Ventes", metric: "Somme · Montant", editable: true },
            { title: "Stocks", count: "Stocks", metric: "", editable: true },
            { title: "Magasins", count: "Magasins", metric: "", editable: true },
            { title: "Produits", count: "Produits", metric: "", editable: true },
          ]} />
          <figcaption className="ui-soft mt-3 text-center">Exemple d’application, avec ses onglets et ses données.</figcaption>
        </figure>
      </section>
    </main>
  );
}

/** Apps of the signed-in account, to go straight back to work. */
function MyApps() {
  const [apps, setApps] = useState<OwnedApp[]>([]);
  useEffect(() => {
    let live = true;
    // Optional here: « Mes applications » reports the errors.
    call<OwnedApp[]>("", "mine").then(r => { if (live) setApps(r); }).catch(() => {});
    return () => { live = false; };
  }, []);
  if (!apps.length) return null;
  return (
    <section className="ui pb-14">
      <h2 className="mb-4 !text-2xl">Reprendre une application</h2>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {apps.slice(0, 6).map(app => (
          <a key={app.key} href={"#/app/" + app.key} className="ui-card flex items-center gap-4 !p-4 hover:border-primary">
            <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-primary-light text-primary"><AppWindow size={22} /></span>
            <span className="min-w-0"><b className="block truncate">{app.title}</b>
              <span className="ui-soft">Créée le {new Date(app.created * 1000).toLocaleDateString("fr-FR")}</span></span>
          </a>
        ))}
      </div>
      {apps.length > 6 && <p className="ui-soft mt-3">Les autres sont dans « Mes applications », en haut de la page.</p>}
    </section>
  );
}

export default ImportPage;
