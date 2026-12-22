import { StrictMode } from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { App } from "./App";
import { initializeTheme } from "./lib/theme";
import { ToastContainer } from "./components/ui/Toast";
import "./styles.css";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/primitives.css";

void import("./lib/ui-generation/ui-generation.css");
void import("./lib/ui-generation/text-image-generation.css");

initializeTheme();

ReactDOM.createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <App />
      <ToastContainer />
    </BrowserRouter>
  </StrictMode>,
);
