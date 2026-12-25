import { Component, type ReactNode } from "react";

/** Without this, any rendering error leaves a blank page. */
export default class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <main className="account-page">
        <h1>L’affichage a rencontré un problème</h1>
        <p>Recharge la page. Si la traduction automatique du navigateur est active, désactive-la pour ce site.</p>
        <button className="account-primary" onClick={() => window.location.reload()}>Recharger la page</button>
      </main>
    );
  }
}
