import { Fragment } from "react";

/*
 * Wissenschaftlicher Name mit Autorenangabe. Gattung und Epitheta stehen kursiv, Autoren,
 * Rangkürzel und das Hybridzeichen aufrecht. Ein „x“ zwischen zwei Namen wird zum „×“.
 */
const RANG = new Set(["subsp.", "ssp.", "var.", "f.", "agg.", "s.l.", "s.str.", "aggr."]);

/* Nach Gattung und Epitheton beginnt die Autorenangabe mit einem Großbuchstaben oder einer Klammer. */
function autorBeginn(woerter: string[]): number {
  return woerter.findIndex(
    (wort, i) => i > 0 && !RANG.has(wort) && wort !== "×" && (/^[A-ZÀ-Ý(]/.test(wort) || wort === "&" || wort === "ex"),
  );
}

/* Wissenschaftlicher Name ohne Autorenangabe. */
export function ohneAutor(name: string): string {
  const woerter = name.split(" ");
  const beginn = autorBeginn(woerter);
  return beginn < 0 ? name : woerter.slice(0, beginn).join(" ");
}

/*
 * Volksname vor dem wissenschaftlichen Namen ohne Autorenangabe, wie in Listen und Kopfzeilen.
 * Ohne Volksnamen in der gewählten Sprache steht nur der wissenschaftliche Name.
 */
/* Wissenschaftlicher Name kursiv, der Volksname daneben. Dieselbe Reihenfolge gilt in Listen,
   Kopfzeilen und in den Sätzen der Beschreibung. */
export function Artpaar({ wissenschaftlich, volksname }: { wissenschaftlich: string; volksname?: string | null }) {
  return (
    <span className="artpaar">
      <span className="art">{ohneAutor(wissenschaftlich)}</span>
      {volksname ? <span className="artpaar-volksname"> {volksname}</span> : null}
    </span>
  );
}

export function Artname({ name }: { name: string }) {
  const woerter = name.replace(/ x /g, " × ").split(" ");
  const beginn = autorBeginn(woerter);
  const teile = woerter.map((wort, i) => ({
    wort,
    kursiv: (beginn < 0 || i < beginn) && !RANG.has(wort) && wort !== "×",
  }));
  return (
    <span className="artname">
      {teile.map((t, i) => (
        <Fragment key={i}>
          {i > 0 && " "}
          {t.kursiv ? <i>{t.wort}</i> : t.wort}
        </Fragment>
      ))}
    </span>
  );
}
