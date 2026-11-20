import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
const App = React.lazy(() => import.meta.env.DEV && import.meta.env.VITE_LOCAL_WORKSPACE === "1" ? import("./workspace/InvestmentApp") : import("./App"));
import "./index.css";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <React.Suspense fallback={<p className="p-8">Cargando GIIC…</p>}><App /></React.Suspense>
    </BrowserRouter>
  </React.StrictMode>
);
