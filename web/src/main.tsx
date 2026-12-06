import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
// Fonts are bundled and served from our own origin (OFL-1.1, via Fontsource): Hanken Grotesk for
// the interface, Noto Sans Telugu and Devanagari for the blood banks' words.
import "@fontsource-variable/hanken-grotesk/wght.css";
import "@fontsource-variable/noto-sans-telugu/wght.css";
import "@fontsource-variable/noto-sans-devanagari/wght.css";
import App from "./App";
import "./theme.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
