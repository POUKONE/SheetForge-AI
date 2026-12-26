import { privacyNotice, useAI } from "../hooks/useAI";
import { useRef, useState } from "react";

import {
  Table2,
  CirclePlay,
  X,
  ArrowRight,
  LoaderCircle,
  AlertCircle,
} from "lucide-react";

import FileUpload from "../components/ui/FileUpload";




type ImportPageProps = {
  onAnalyze: (file: File, headerRow?: number) => Promise<void>;
  loading: boolean;
  error: string;
  onReset: () => void;
};

function ImportPage({
  onAnalyze,
  loading,
  error,
  onReset,
}: ImportPageProps) {
  const ai = useAI();
  const demo = useRef<HTMLDialogElement>(null);
  const player = useRef<HTMLVideoElement>(null);
  const [demoError, setDemoError] = useState("");
  const [fetching, setFetching] = useState(false);
  const demoPath = import.meta.env.BASE_URL + "demo/";
  const workbook = "SheetForge_Demo_V6.xlsx";
  const video = demoPath + "SheetForge_Navigation_EN.mp4";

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
    <main
      className="
        mx-auto grid min-h-[calc(100vh-85px)]
        max-w-[1600px] grid-cols-1
        items-center gap-12
        px-6 py-12
        lg:grid-cols-2 lg:px-16
      "
    >
      {/* Partie gauche */}
      <section className="w-full max-w-[650px]">
        <div
          className="
            mb-7 flex items-center gap-4
            text-primary
          "
        >
          <Table2 size={36} strokeWidth={1.8} />

          <span
            className="
              text-sm font-bold uppercase
              tracking-[0.2em] md:text-lg
            "
          >
            Nouveau projet
          </span>
        </div>

        <h1
          className="
            text-4xl font-extrabold
            leading-[1.1] tracking-[-0.045em]
            text-heading
            md:text-5xl xl:text-6xl
          "
        >
          Transforme ton classeur
          <br />
          en application.
        </h1>

        <p
          className="
            mb-10 mt-6 text-lg
            leading-relaxed text-muted
            md:text-xl lg:text-2xl
          "
        >
          Importe ton fichier Excel, vérifie ses règles
          et crée une application prête à l’emploi.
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
            const media = player.current;
            if (media) {
              media.src = video;
              void media.play().catch(() => { /* Native controls remain available. */ });
            }
          }}
          className="
            mt-7 flex cursor-pointer items-center gap-3 hover:text-primary disabled:opacity-60
            text-base font-medium text-heading
            md:text-lg
          "
        >
          <CirclePlay
            size={28}
            className="text-primary"
          />

          <span className="underline underline-offset-4">
            Essayer le classeur de démonstration
          </span>
        </button>

        <dialog
          ref={demo}
          aria-labelledby="demo-title"
          className="m-auto max-h-[94dvh] w-[94vw] max-w-4xl overflow-auto rounded-3xl bg-white text-heading shadow-2xl backdrop:bg-black/70"
          onClose={() => {
            const media = player.current;
            if (media) {
              media.pause();
              media.removeAttribute("src");
              media.load();
            }
          }}
        >
          <header className="flex items-center justify-between gap-3 px-5 py-4">
            <div>
              <h2 id="demo-title" className="text-xl font-bold">Suivi de l’énergie</h2>
              <p className="text-sm text-muted">Visite guidée de SheetForge · vidéo en anglais · 2 min 09 s</p>
            </div>
            <button type="button" aria-label="Fermer la démonstration" onClick={() => demo.current?.close()}
              className="cursor-pointer rounded-full border border-border p-2 hover:bg-gray-100">
              <X size={20} />
            </button>
          </header>
          <video ref={player} controls playsInline preload="none" aria-label="Visite guidée de SheetForge, sous-titrée en anglais"
            className="block max-h-[57dvh] w-full bg-black" style={{aspectRatio: "1360 / 1000"}} />
          <footer className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
            <div className="text-sm">
              <p className="mb-1">2 sites · 4 relevés · Données fictives</p>
              <a className="text-primary underline" href={demoPath + workbook} download>Télécharger le classeur</a>
              <a className="ml-4 text-primary underline" href={video} download>Télécharger la vidéo</a>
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
            relative flex w-full
            items-center justify-center
    "
>
      <div
    className="hero-illustration"
    role="img"
    aria-label="Un classeur Excel qui se transforme en application métier"
  />
    </section>
        </main>
  );
}

export default ImportPage;
