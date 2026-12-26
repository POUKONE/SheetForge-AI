import { useRef, useState } from "react";
import type { DragEvent, ChangeEvent } from "react";
import {
  Upload,
  FileSpreadsheet,
  X,
  AlertCircle,
} from "lucide-react";

type FileUploadProps = {
  onFileSelect: (file: File | null) => void;
};

function FileUpload({ onFileSelect }: FileUploadProps) {
  const [isDragging, setIsDragging] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState("");

  const inputRef = useRef<HTMLInputElement>(null);

  const MAX_FILE_SIZE = 5_000_000;

  const validateFile = (selectedFile: File) => {
    setError("");

    if (!selectedFile.name.toLowerCase().endsWith(".xlsx")) {
      setError("Seuls les fichiers Excel (.xlsx) sont acceptés.");
      return;
    }

    if (selectedFile.size > MAX_FILE_SIZE) {
      setError("Le fichier ne doit pas dépasser 5 Mo.");
      return;
    }

    if (selectedFile.size === 0) {
      setError("Ce fichier est vide.");
      return;
    }

    setFile(selectedFile);
    onFileSelect(selectedFile);
  };

  const handleFileChange = (
    event: ChangeEvent<HTMLInputElement>
  ) => {
    const selectedFile = event.target.files?.[0];

    if (selectedFile) {
      validateFile(selectedFile);
    }

    event.target.value = "";
  };

  const handleDragOver = (
    event: DragEvent<HTMLDivElement>
  ) => {
    event.preventDefault();
    setIsDragging(true);
  };

  const handleDragLeave = (
    event: DragEvent<HTMLDivElement>
  ) => {
    event.preventDefault();

    if (!event.currentTarget.contains(event.relatedTarget as Node)) {
      setIsDragging(false);
    }
  };

  const handleDrop = (
    event: DragEvent<HTMLDivElement>
  ) => {
    event.preventDefault();
    setIsDragging(false);

    const files = event.dataTransfer.files;

    if (files.length !== 1) {
      setError("Dépose un seul fichier à la fois.");
      return;
    }

    validateFile(files[0]);
  };

  const removeFile = () => {
    setFile(null);
    setError("");
    onFileSelect(null);
  };

  return (
    <div className="w-full">
      <input
        ref={inputRef}
        type="file"
        accept=".xlsx"
        onChange={handleFileChange}
        className="hidden"
      />

      <div
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        className={`
          flex min-h-[260px] w-full flex-col
          items-center justify-center
          rounded-2xl border-2 border-dashed
          p-8 text-center transition-all duration-300
          ${
            isDragging
              ? "border-primary bg-primary-light"
              : "border-primary bg-white"
          }
        `}
      >
        {!file ? (
          <>
            <Upload
              size={46}
              strokeWidth={2}
              className="mb-4 text-primary"
            />

            <h2 className="text-xl font-bold text-heading md:text-2xl">
              Dépose ton fichier Excel ici
            </h2>

            <p className="mt-2 text-base text-muted">
              .xlsx · 5 Mo maximum
            </p>

            <button
              type="button"
              onClick={() => inputRef.current?.click()}
              className="
                mt-6 rounded-xl bg-primary
                px-12 py-3.5 text-lg font-semibold
                text-white transition-all duration-200
                hover:bg-primary-dark
                active:scale-95
              "
            >
              Choisir un fichier
            </button>
          </>
        ) : (
          <>
            <FileSpreadsheet
              size={48}
              className="mb-4 text-primary"
            />

            <h3 className="max-w-full break-all text-lg font-semibold">
              {file.name}
            </h3>

            <p className="mt-2 text-muted">
              {(file.size / 1_000_000).toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} Mo
            </p>

            <button
              type="button"
              onClick={removeFile}
              className="
                mt-5 flex items-center gap-2
                text-sm font-medium text-red-600
                hover:text-red-800
              "
            >
              <X size={18} />
              Retirer le fichier
            </button>
          </>
        )}
      </div>

      {error && (
        <div
          role="alert"
          className="
            mt-4 flex items-center gap-3
            rounded-xl bg-red-50 p-4
            text-sm text-red-700
          "
        >
          <AlertCircle size={20} />
          {error}
        </div>
      )}
    </div>
  );
}

export default FileUpload;