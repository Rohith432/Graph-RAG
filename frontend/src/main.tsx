import "@fontsource-variable/atkinson-hyperlegible-next/index.css";
import "@fontsource-variable/literata/wght.css";
import "./styles.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { takeToken } from "./session";
import { applyTheme, initialTheme } from "./theme";

const theme = initialTheme();
applyTheme(theme);
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App initialToken={takeToken()} initialTheme={theme} />
  </StrictMode>,
);
