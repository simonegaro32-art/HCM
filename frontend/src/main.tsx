import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { leggiLinkDaUrl } from "./api/link";
import Radice from "./Radice";
import "./stile/token.css";
import "./stile/hub.css";

// Prima del rendering (e fuori da StrictMode): il token si legge una volta e la barra dell'indirizzo si ripulisce.
const link = leggiLinkDaUrl(window.location, window.history);
const radice = document.getElementById("radice");
if (radice) {
  createRoot(radice).render(
    <StrictMode>
      <Radice link={link} />
    </StrictMode>,
  );
}
