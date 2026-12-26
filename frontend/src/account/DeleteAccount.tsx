import { useState, type FormEvent } from "react";
import { deleteAccount } from "./actions";

/** The password is asked again: an unattended session is not enough. */
export default function DeleteAccount({ email, cancel, done }: { email: string; cancel: () => void; done: () => void }) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      await deleteAccount(email, password);
      done();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <form className="account-form" onSubmit={submit}>
      <p>Ton compte <strong>{email}</strong>, toutes tes applications et leurs fiches seront supprimés définitivement.
        Personne ne pourra les récupérer.</p>
      <p>Pour garder tes données, ouvre d’abord chaque application et utilise « Exporter Excel ».</p>
      <label>
        Mot de passe
        <input type="password" autoComplete="current-password" required maxLength={72} value={password}
          onChange={e => setPassword(e.target.value)} />
      </label>
      {error && <p role="alert">{error}</p>}
      <button className="account-primary account-danger" disabled={busy}>
        {busy ? "Suppression en cours…" : "Supprimer définitivement mon compte"}
      </button>
      <button type="button" className="account-link" disabled={busy} onClick={cancel}>Annuler</button>
    </form>
  );
}
