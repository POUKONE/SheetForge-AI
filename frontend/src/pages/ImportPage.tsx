import { useState } from "react";
import { Table2, CirclePlay } from "lucide-react";

import FileUpload from "../components/ui/FileUpload";

function ImportPage() {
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
          Import your inventory, review the rules,
          and build an app your team can use.
        </p>

        <FileUpload onFileSelect={setSelectedFile} />

        {selectedFile && (
          <p className="mt-4 font-medium text-primary">
            Workbook selected successfully.
          </p>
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