import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./stile/token.css";
import "./stile/hub.css";

const radice = document.getElementById("radice");
if (radice) {
  createRoot(radice).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
}
