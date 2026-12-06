import "@fontsource-variable/source-sans-3/wght.css";
import "@fontsource-variable/source-sans-3/wght-italic.css";
import "@fontsource-variable/source-code-pro/wght.css";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/components.css";
import "./styles/shell.css";
import "./styles/pages.css";
import "./styles/erhebung.css";
import "./styles/foto.css";
import "./styles/begutachtung.css";
import "./styles/auswertung.css";
import "./styles/betrieb.css";
import "./styles/oeffentlich.css";
import "./styles/entwickler.css";
import "./styles/qualitaet.css";
import "./styles/berichte.css";
import "./styles/feld.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";

const root = document.getElementById("root");
if (root) {
  createRoot(root).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
}
