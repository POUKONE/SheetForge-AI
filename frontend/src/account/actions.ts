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
  if (!supabase) throw new Error("Comptes non configurés. Renseigne VITE_SUPABASE_URL et VITE_SUPABASE_PUBLISHABLE_KEY.");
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

export async function logout() {
  const { error } = await client().auth.signOut({ scope: "local" });
  check(error);
}
