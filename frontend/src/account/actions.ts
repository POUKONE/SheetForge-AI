import { call } from "../generated/model";
import { supabase } from "./supabase";

const MESSAGES: Record<string, string> = {
  invalid_credentials: "E-mail ou mot de passe incorrect.",
  email_not_confirmed: "Confirme d’abord ton adresse grâce au lien reçu par e-mail.",
  email_address_invalid: "Adresse e-mail invalide.",
  user_already_exists: "Un compte existe déjà avec cette adresse.",
  email_exists: "Un compte existe déjà avec cette adresse.",
  weak_password: "Mot de passe trop faible. Choisis-en un plus long ou plus varié.",
  same_password: "Choisis un mot de passe différent de l’ancien.",
  signup_disabled: "Les inscriptions sont fermées pour le moment.",
  over_email_send_rate_limit: "Trop d’e-mails envoyés. Réessaie plus tard.",
  over_request_rate_limit: "Trop de tentatives. Réessaie dans quelques minutes.",
};

function client() {
  // Both VITE_SUPABASE_ variables are needed, see frontend/.env.example.
  if (!supabase) throw new Error("La connexion est indisponible pour le moment. Réessaie plus tard.");
  return supabase;
}

function check(error: { code?: string; name: string } | null) {
  if (!error) return;
  if (error.name === "AuthRetryableFetchError") throw new Error("Service de connexion injoignable. Réessaie dans un instant.");
  throw new Error(MESSAGES[error.code ?? ""] ?? "Action impossible. Réessaie dans un instant.");
}

const home = () => window.location.origin + import.meta.env.BASE_URL;

export async function login(email: string, password: string) {
  const { error } = await client().auth.signInWithPassword({ email, password });
  check(error);
}

/** Return true when signed in at once, false when the address must be confirmed first. */
export async function register(email: string, password: string) {
  const { data, error } = await client().auth.signUp({ email, password, options: { emailRedirectTo: home() } });
  check(error);
  return !!data.session;
}

export async function sendReset(email: string) {
  const { error } = await client().auth.resetPasswordForEmail(email, { redirectTo: home() });
  check(error);
}

export async function changePassword(password: string) {
  const { error } = await client().auth.updateUser({ password });
  check(error);
}

/** Delete the data, then the account. Nothing is deleted when the last step is known to be impossible. */
export async function deleteAccount(email: string, password: string) {
  await login(email, password);
  const ready = await client().rpc("delete_my_account", { confirmed: false });
  if (ready.error) {
    throw new Error(ready.error.code === "PGRST202"
      ? "La fermeture de compte n’est pas encore activée sur ce site. Rien n’a été supprimé."
      : "Service des comptes injoignable. Rien n’a été supprimé. Réessaie dans un instant.");
  }
  await call("", "/api/account?confirmed=true", "DELETE");
  const { error } = await client().rpc("delete_my_account", { confirmed: true });
  if (error) throw new Error("Tes applications sont supprimées, mais ton compte n’est pas encore fermé. Réessaie dans un instant.");
  // The account is gone: only this browser's session is left to clear.
  await client().auth.signOut({ scope: "local" });
}

export async function logout() {
  const { error } = await client().auth.signOut({ scope: "local" });
  check(error);
}
