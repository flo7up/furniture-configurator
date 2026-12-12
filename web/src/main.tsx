import { createRoot } from "react-dom/client";
import App from "./App";
import "./styles.css";

// No StrictMode: drei's <Html> labels lose their DOM nodes under its double mount.
createRoot(document.getElementById("root")!).render(<App />);
