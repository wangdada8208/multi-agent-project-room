import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { App } from "./App";
import { initializeTheme } from "./lib/theme";
import { ToastContainer } from "./components/ui/Toast";
import "./styles.css";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/primitives.css";

initializeTheme();

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <App />
      <ToastContainer />
    </BrowserRouter>
  </React.StrictMode>,
);
