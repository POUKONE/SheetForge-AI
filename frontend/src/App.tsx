import {useEffect,useState} from "react";
import Workspace from "./generated/Workspace";
import Navbar from "./components/layout/Navbar";

import ImportPage from "./pages/ImportPage";
import PreparePage from "./pages/PreparePage";

import {
  useWorkbookAnalysis,
} from "./hooks/useWorkbookAnalysis";

import "./App.css";


function App() {
  const [hash,setHash]=useState(window.location.hash);
  useEffect(()=>{
    const onHash=()=>setHash(window.location.hash);
    window.addEventListener("hashchange",onHash);
    return ()=>window.removeEventListener("hashchange",onHash);
  },[]);
  const appId=/^#\/app\/([a-f0-9]{64})$/.exec(hash)?.[1];

  const {
    session,
    loading,
    error,
    analyze,
    reset,
  } = useWorkbookAnalysis();


  if(appId)return <Workspace key={appId} appKey={appId}/>;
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
