import { useState } from "react";

import {
  Table2,
  CirclePlay,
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
            New project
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
          Turn your spreadsheet
          <br />
          into a working app.
        </h1>

        <p
          className="
            mb-10 mt-6 text-lg
            leading-relaxed text-muted
            md:text-xl lg:text-2xl
          "
        >
          Import your spreadsheet, review its rules,
          and build an app your team can use.
        </p>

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

        Analyzing workbook...
      </>
    ) : (
      <>
        Analyze workbook
        <ArrowRight size={22} />
      </>
    )}
  </button>
)}

        <button
          type="button"
          disabled
          title="Demo workbook coming soon"
          className="
            mt-7 flex items-center gap-3
            text-base font-medium text-heading
            md:text-lg
          "
        >
          <CirclePlay
            size={28}
            className="text-primary"
          />

          <span className="underline underline-offset-4">
            Try the demo workbook
          </span>
        </button>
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
    aria-label="Spreadsheet transforming into a business application"
  />
    </section>
        </main>
  );
}

export default ImportPage;
