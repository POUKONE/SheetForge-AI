import Navbar from "./components/layout/Navbar";
import ImportPage from "./pages/ImportPage";

import "./App.css";

function App() {
  return (
    <div className="min-h-screen bg-background">
      <Navbar currentStep={1} />

      <ImportPage />
    </div>
  );
}

export default App;