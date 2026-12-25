import { useState, type FormEvent } from "react";
import { login, register, sendReset } from "./actions";
import { useAccount } from "./context";

type Mode = "login" | "register" | "forgot";
const SUBMIT: Record<Mode, string> = {
  login: "Se connecter",
  register: "Créer mon compte",
  forgot: "Recevoir un lien",
};

export default function LoginForm() {
  const { signedIn } = useAccount();
  const [mode, setMode] = useState<Mode>("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  function change(next: Mode) {
    setMode(next);
    setError("");
    setNotice("");
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    const address = email.trim();
    setError("");
    setNotice("");
    setBusy(true);
    try {
      if (mode === "forgot") {
        await sendReset(address);
        setNotice("Si un compte existe pour cette adresse, un lien vient d’être envoyé.");
      } else if (mode === "login") {
        await login(address, password);
        signedIn(address);
      } else if (await register(address, password)) {
        signedIn(address);
      } else {
        setMode("login");
        setNotice("Consulte ta boîte mail et clique sur le lien pour activer ton compte.");
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="account-form" onSubmit={submit}>
      <label>
        E-mail
        <input type="email" autoComplete="email" required maxLength={254} value={email}
          onChange={e => setEmail(e.target.value)} />
      </label>
      {mode !== "forgot" && <label>
        Mot de passe
        <input type="password" autoComplete={mode === "register" ? "new-password" : "current-password"} required
          minLength={mode === "register" ? 10 : undefined} maxLength={72} value={password}
          onChange={e => setPassword(e.target.value)} />
        {mode === "register" && <small>10 caractères minimum</small>}
      </label>}
      {error && <p role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      <button className="account-primary" disabled={busy}>{SUBMIT[mode]}</button>
      <div className="account-options">
        {mode === "login" ? <>
          <button type="button" className="account-link" onClick={() => change("register")}>Créer un compte</button>
          <button type="button" className="account-link" onClick={() => change("forgot")}>Mot de passe oublié</button>
        </> : <button type="button" className="account-link" onClick={() => change("login")}>Revenir à la connexion</button>}
      </div>
    </form>
  );
}
