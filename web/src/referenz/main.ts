import "@fontsource-variable/source-sans-3/wght.css";
import "@fontsource-variable/source-code-pro/wght.css";
import "../styles/tokens.css";
import "./referenz.css";
import "rapidoc";

/* Name und Akzentfarbe der Instanz übernehmen, die Referenz bleibt auch ohne sie lesbar. */
async function erscheinung(): Promise<void> {
  try {
    const antwort = await fetch("/api/v1/interface/instance", { headers: { accept: "application/json" } });
    if (!antwort.ok) return;
    const instanz = (await antwort.json()) as { name?: string; accent_color?: string };
    const element = document.getElementById("referenz");
    if (instanz.accent_color && element) element.setAttribute("primary-color", instanz.accent_color);
    const marke = document.querySelector(".referenz-marke");
    if (instanz.name && marke) {
      marke.textContent = instanz.name;
      document.title = `Schnittstelle · ${instanz.name}`;
    }
  } catch {
    /* Ohne Antwort bleibt die Standarddarstellung. */
  }
}

void erscheinung();
