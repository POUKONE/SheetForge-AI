import Navbar from "./components/layout/Navbar";

import ImportPage from "./pages/ImportPage";
import PreparePage from "./pages/PreparePage";

import {
  useWorkbookAnalysis,
} from "./hooks/useWorkbookAnalysis";

import "./App.css";


function App() {

  const {
    session,
    loading,
    error,
    analyze,
    reset,
  } = useWorkbookAnalysis();


  return (
    <div className="min-h-screen bg-background">

      <Navbar currentStep={session ? 2 : 1} />

      {session ? (
        <PreparePage
          {...session}
          onBack={reset}
        />
      ) : (
        <ImportPage
          onAnalyze={analyze}
          loading={loading}
          error={error}
          onReset={reset}
        />
      )}

    </div>
  );
}

export default App;
