// Attesa massima delle query asincrone di Testing Library (findBy*, waitFor). Il valore predefinito di 1 s faceva
// fallire a caso prove corrette sui runner CI carichi (es. operatori.test.tsx, 412 sul dettaglio): 5 s danno margine
// senza cambiare cosa si verifica. Una prova che aspetta qualcosa che non arriva fallisce comunque.
import { configure } from "@testing-library/react";

configure({ asyncUtilTimeout: 5000 });
