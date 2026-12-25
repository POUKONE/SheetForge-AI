import { useState, type FormEvent } from "react";
import { changePassword } from "./actions";

/** Shown after the user follows the reset link received by e-mail. */
export default function NewPassword({ done }: { done: () => void }) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      await changePassword(password);
      done();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <form className="account-form" onSubmit={submit}>
      <label>
        Nouveau mot de passe
        <input type="password" autoComplete="new-password" required minLength={10} maxLength={72} value={password}
          onChange={e => setPassword(e.target.value)} />
        <small>10 caractères minimum</small>
      </label>
      {error && <p role="alert">{error}</p>}
      <button className="account-primary" disabled={busy}>Enregistrer</button>
    </form>
  );
}
