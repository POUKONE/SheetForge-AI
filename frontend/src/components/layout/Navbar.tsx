import { useRef } from "react";
import { CircleHelp, Check, X } from "lucide-react";
import { useAccount } from "../../account/context";

type NavbarProps = {
  currentStep: 1 | 2 | 3;
};

const steps = [
  { id: 1, label: "Import" },
  { id: 2, label: "Préparation" },
  { id: 3, label: "Création" },
];

function Navbar({ currentStep }: NavbarProps) {
  const { user, openAccount } = useAccount();
  const helpDialog = useRef<HTMLDialogElement>(null);

  return (
    <header className="sticky top-0 z-20 w-full border-b border-border bg-white">
      <div
        className="
          mx-auto flex max-w-[1600px] flex-wrap
          items-center justify-between gap-x-3 gap-y-2 md:gap-x-5
          px-4 py-2.5 md:px-8
        "
      >
        {/* Logo SheetForge */}
        <div className="flex items-center gap-2 sm:gap-3">
          <div
            className="sheetforge-logo"
            aria-hidden="true"
          >
            <span />
            <span />
            <span />
          </div>

          <div className="flex items-start">
            <span
              className="
                text-lg font-extrabold sm:text-xl
                tracking-tight text-heading md:text-2xl
              "
            >
              SheetForge
            </span>

            <span className="ml-1 text-sm font-bold text-primary">
              AI
            </span>
          </div>
        </div>

        {/* Indicateur de progression */}
        <nav
          aria-label="Progression du projet"
          className="
            order-3 flex w-full items-center
            justify-center lg:order-2 lg:w-auto
          "
        >
          {steps.map((step, index) => {
            const isActive = currentStep === step.id;
            const isCompleted = currentStep > step.id;

            return (
              <div
                key={step.id}
                className="flex items-center"
                aria-current={isActive ? "step" : undefined}
              >
                <div className="flex items-center gap-2">
                  <div
                    className={`
                      flex h-7 w-7 items-center justify-center
                      rounded-full border text-sm font-semibold
                      transition-all duration-300
                      lg:h-8 lg:w-8
                      ${
                        isActive
                          ? "border-primary bg-primary text-white"
                          : isCompleted
                          ? "border-primary text-primary"
                          : "border-gray-400 text-heading"
                      }
                    `}
                  >
                    {isCompleted ? (
                      <Check size={16} />
                    ) : (
                      step.id
                    )}
                  </div>

                  <span
                    className={`
                      text-xs sm:text-sm
                      ${
                        isActive
                          ? "font-bold text-primary"
                          : "font-medium text-heading"
                      }
                    `}
                  >
                    {step.label}
                  </span>
                </div>

                {index < steps.length - 1 && (
                  <div
                    className={`
                      mx-1.5 h-px w-2 sm:mx-2 sm:w-4 lg:mx-4 lg:w-12
                      ${
                        isCompleted
                          ? "bg-primary"
                          : "bg-gray-300"
                      }
                    `}
                  />
                )}
              </div>
            );
          })}
        </nav>

        {/* Aide et profil */}
        <div className="order-2 flex items-center gap-2 sm:gap-3 lg:order-3">
          <button
            type="button"
            aria-label="Aide"
            onClick={() => helpDialog.current?.showModal()}
            className="text-heading transition-colors hover:text-primary"
          >
            <CircleHelp size={26} strokeWidth={1.6} />
          </button>

          <button
            type="button"
            onClick={() => openAccount()}
            className="
              whitespace-nowrap rounded-xl bg-heading px-3 py-2.5 text-[13px] sm:px-4 sm:text-sm
              font-semibold text-white
            "
          >
            {user ? "Mes applications" : "Se connecter"}
          </button>
        </div>
      </div>

      {/* Fenêtre d'aide */}
      <dialog
        ref={helpDialog}
        className="
          m-auto w-[90%] max-w-md rounded-2xl
          bg-white p-7 text-heading shadow-xl
          backdrop:bg-black/40
        "
      >
        <div className="mb-5 flex items-center justify-between">
          <h2 className="text-xl font-bold">
            Comment ça marche
          </h2>

          <button
            aria-label="Fermer"
            onClick={() => helpDialog.current?.close()}
          >
            <X size={22} />
          </button>
        </div>

        <ol className="list-decimal space-y-3 pl-5 text-muted">
          <li>Importe ton classeur Excel.</li>
          <li>Vérifie les données et ajuste tes règles métier.</li>
          <li>Crée ton application, puis exporte-la si besoin.</li>
        </ol>
      </dialog>
    </header>
  );
}

export default Navbar;