import { createContext, useContext } from "react";

export type Account = {
  /** undefined while loading, null when signed out, otherwise the e-mail. */
  user: string | null | undefined;
  /** Called by the form once Supabase has accepted the sign-in. */
  signedIn: (email: string) => void;
  /** Open the account window. `then` runs once, right after a sign-in. */
  openAccount: (then?: () => void) => void;
};

export const AccountContext = createContext<Account | null>(null);

export function useAccount(): Account {
  const account = useContext(AccountContext);
  if (!account) throw new Error("AccountProvider manquant.");
  return account;
}
