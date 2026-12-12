import { lazy, Suspense, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./styles.css";

// The owner's Quality page loads on demand: people designing furniture never download it.
const QualityPage = lazy(() => import("./ui/QualityPage"));

function Root() {
  const [quality, setQuality] = useState(location.hash.startsWith("#/quality"));
  useEffect(() => {
    const onHash = () => setQuality(location.hash.startsWith("#/quality"));
    addEventListener("hashchange", onHash);
    return () => removeEventListener("hashchange", onHash);
  }, []);
  if (quality) {
    return (
      <Suspense fallback={<div className="q-loading">Loading…</div>}>
        <QualityPage />
      </Suspense>
    );
  }
  return <App />;
}

// No StrictMode: drei's <Html> labels lose their DOM nodes under its double mount.
createRoot(document.getElementById("root")!).render(<Root />);
