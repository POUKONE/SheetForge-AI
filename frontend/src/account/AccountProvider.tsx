import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { X } from "lucide-react";
import { call } from "../generated/model";
import { SIGNED_OUT } from "../services/api";
import { logout } from "./actions";
import { AccountContext } from "./context";
import DeleteAccount from "./DeleteAccount";
import LoginForm from "./LoginForm";
import NewPassword from "./NewPassword";
import { supabase } from "./supabase";
import "./account.css";

type Usage = Record<"apps" | "imports", { used: number; limit: number }>;
type OwnedApp = { key: string; title: string; created: number };

function OwnedApps({ close }: { close: () => void }) {
  const [apps, setApps] = useState<OwnedApp[]>();
  const [usage, setUsage] = useState<Usage>();
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    // Optional: the list stays useful without it.
    call<Usage>("", "/api/account").then(r => { if (live) setUsage(r); }).catch(() => {});
    call<OwnedApp[]>("", "mine").then(r => { if (live) setApps(r); }).catch(e => { if (live) setError(e.message); });
    return () => { live = false; };
  }, []);
  if (error) return <p role="alert">{error}</p>;
  if (!apps) return <p role="status">Chargement…</p>;
  return (<>
    {!apps.length && <p>Aucune application pour l’instant. Importe un classeur pour créer la première.</p>}
    <ul>
      {apps.map(app => (
        <li key={app.key}>
          <a href={"#/app/" + app.key} onClick={close}>{app.title}</a>
          <span>{new Date(app.created * 1000).toLocaleDateString("fr-FR")}</span>
        </li>
      ))}
    </ul>
    {usage && <p className="account-usage">{usage.apps.used} application(s) sur {usage.apps.limit} · {usage.imports.used} analyse(s) de classeur sur {usage.imports.limit} aujourd’hui</p>}
  </>);
}

export default function AccountProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<string | null | undefined>(supabase ? undefined : null);
  const [open, setOpen] = useState(false);
  const [recovering, setRecovering] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleted, setDeleted] = useState(false);
  const [error, setError] = useState("");
  const dialog = useRef<HTMLDialogElement>(null);
  const next = useRef<() => void>(undefined);

  const openAccount = useCallback((then?: () => void) => {
    next.current = then;
    setError("");
    setDeleting(false);
    setDeleted(false);
    setOpen(true);
    if (!dialog.current?.open) dialog.current?.showModal();
  }, []);
  const signedIn = useCallback((email: string) => {
    const then = next.current;
    next.current = undefined;
    setUser(email);
    if (then) {
      dialog.current?.close();
      then();
    }
  }, []);

  useEffect(() => {
    if (!supabase) return;
    // Also fires for sign-ins and sign-outs made in another tab.
    const { data } = supabase.auth.onAuthStateChange((event, session) => {
      setUser(session ? session.user.email ?? session.user.id : null);
      if (event === "PASSWORD_RECOVERY") {
        setRecovering(true);
        openAccount();
      }
    });
    return () => data.subscription.unsubscribe();
  }, [openAccount]);
  useEffect(() => {
    const ask = () => {
      setUser(null);
      // Une application ouverte affiche déjà sa propre page de connexion.
      if (!window.location.hash.startsWith("#/app/")) openAccount(() => {});
    };
    window.addEventListener(SIGNED_OUT, ask);
    return () => window.removeEventListener(SIGNED_OUT, ask);
  }, [openAccount]);
  const account = useMemo(() => ({ user, signedIn, openAccount }), [user, signedIn, openAccount]);

  async function leave() {
    try {
      await logout();
      dialog.current?.close();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const title = recovering ? "Nouveau mot de passe" : deleted ? "Compte supprimé" : !user ? "Mon compte" : deleting ? "Supprimer mon compte" : "Mes applications";
  // "close" arrive en différé : la fenêtre peut déjà être rouverte, d'où la lecture de son état réel.
  return (
    <AccountContext.Provider value={account}>
      {children}
      <dialog ref={dialog} className="account-dialog" aria-labelledby="account-title"
        onClose={() => {
          if (dialog.current?.open) return;
          setOpen(false);
          next.current = undefined;
        }}>
        <div className="account-head">
          <h2 id="account-title">{title}</h2>
          <button aria-label="Fermer" onClick={() => dialog.current?.close()}><X size={22} /></button>
        </div>
        {open && (recovering ? <NewPassword done={() => setRecovering(false)} /> : deleted ? (
          <p role="status">Ton compte, tes applications et leurs fiches ont été supprimés.</p>
        ) : user && deleting ? (
          <DeleteAccount email={user} cancel={() => setDeleting(false)} done={() => {
            setUser(null);
            setDeleted(true);
            if (window.location.hash.startsWith("#/app/")) window.location.hash = "#/";
          }} />
        ) : user ? (
          <>
            <OwnedApps key={user} close={() => dialog.current?.close()} />
            {error && <p role="alert">{error}</p>}
            <div className="account-foot">
              <span>{user}</span>
              <button className="account-link" onClick={leave}>Se déconnecter</button>
            </div>
            <button className="account-link account-remove" onClick={() => setDeleting(true)}>Supprimer mon compte</button>
          </>
        ) : <LoginForm />)}
      </dialog>
    </AccountContext.Provider>
  );
}
