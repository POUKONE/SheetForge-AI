import {useEffect,useState} from "react";
import Workspace from "./generated/Workspace";
import {useAccount} from "./account/context";
import LoginForm from "./account/LoginForm";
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
  const [,appId,view,index]=/^#\/app\/([a-f0-9]{64})(?:\/([a-z]+))?(?:\/(\d+))?$/.exec(hash)??[];

  const {user,openAccount}=useAccount();
  const [review,setReview]=useState(false);

  const {
    session,
    loading,
    error,
    analyze,
    reset,
  } = useWorkbookAnalysis();


  if(appId&&user===undefined)return null;
  if(appId&&!user)return <main className="account-page">
    <h1>Connecte-toi pour ouvrir cette application</h1>
    <LoginForm/>
    <a href="#/">Retour à SheetForge</a>
  </main>;
  if(appId&&user)return <Workspace key={appId+user} appKey={appId} view={view} index={Number(index??0)}/>;
  return (
    <div className="shell min-h-screen bg-background">

      <Navbar currentStep={!session ? 1 : review ? 3 : 2} />

      {session ? (
        <PreparePage
          {...session}
          review={review}
          setReview={setReview}
          onBack={reset}
        />
      ) : (
        <ImportPage
          onAnalyze={async (file,headerRow)=>{
            if(user===null)openAccount(()=>void analyze(file,headerRow));
            else await analyze(file,headerRow);
          }}
          loading={loading}
          error={error}
          onReset={reset}
          user={user}
        />
      )}

    </div>
  );
}

export default App;
