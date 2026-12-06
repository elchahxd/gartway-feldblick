import type { Sprache } from "./index";

/*
 * Volksnamen je Sprache. Die englischen Namen stammen aus verschiedenen Artenlisten und sind
 * uneinheitlich geschrieben. Die Anzeige setzt sie nach dem ersten Wort klein, Eigennamen
 * bleiben groß. Im Englischen erscheint nie ein deutscher Name, dann steht nur der
 * wissenschaftliche Name.
 */
const EIGENNAMEN = new Set([
  "St",
  "St.",
  "John's",
  "King",
  "Henry",
  "Jacob's",
  "Anne's",
  "Solomon's",
  "Venus's",
  "Mary's",
  "Lady's",
  "Canterbury",
  "Deptford",
  "Nottingham",
  "Cheddar",
  "Jersey",
  "Welsh",
  "English",
  "Scottish",
  "Irish",
  "Spanish",
  "Italian",
  "French",
  "German",
  "Dutch",
  "Canadian",
  "American",
]);

function klein(teil: string): string {
  const rest = teil.slice(1);
  const gross = teil.charAt(0) === teil.charAt(0).toUpperCase() && rest === rest.toLowerCase();
  return teil.length > 1 && gross ? teil.charAt(0).toLowerCase() + rest : teil;
}

/* Schreibweisen aus den Quellen, die im Englischen falsch sind, etwa „Birds-Foot Trefoil“. */
const KORREKTUREN: [RegExp, string][] = [[/\b([Bb])irds-([Ff])oot\b/g, "$1ird's-$2oot"]];

export function englischerName(name: string): string {
  return KORREKTUREN.reduce((text, [muster, ersatz]) => text.replace(muster, ersatz), name)
    .split(" ")
    .map((wort, i) =>
      wort
        .split("-")
        .map((teil, j) => ((i === 0 && j === 0) || EIGENNAMEN.has(teil) ? teil : klein(teil)))
        .join("-"),
    )
    .join(" ");
}

export function volksname(namen: { name_de: string | null; name_en: string | null }, sprache: Sprache): string | null {
  if (sprache === "de") return namen.name_de;
  return namen.name_en ? englischerName(namen.name_en) : null;
}
