/*
 * Punktsymbole für Karte und Legende. Die Form trägt dieselbe Aussage wie die Farbe, damit ein
 * Zustand auch ohne Farbsehen und im Graustufendruck erkennbar bleibt.
 */

export type Form = "kreis" | "ring" | "quadrat" | "raute" | "dreieck";

export interface KartenSymbol {
  form: Form;
  farbe: string;
  /** Äußerer Rand, etwa für unsichere Bestimmungen. Ohne Angabe ein schmaler weißer Saum. */
  rand?: string;
}

/** Seitenlänge der Symbolfläche in CSS-Pixeln. */
export const SYMBOLGROESSE = 22;

/* Umriss in einem Feld von 22 mal 22 Pixeln mit Mittelpunkt 11, 11. */
export function umriss(form: Form): string {
  switch (form) {
    case "quadrat":
      return "M5.5 5.5H16.5V16.5H5.5Z";
    case "raute":
      return "M11 3.5L18.5 11L11 18.5L3.5 11Z";
    case "dreieck":
      return "M11 3.5L19 17.5H3Z";
    default:
      return "M11 4.5A6.5 6.5 0 1 1 10.99 4.5Z";
  }
}

/** Füllung und Linien eines Symbols, gemeinsam für Leinwand und SVG. */
export function zeichnung(symbol: KartenSymbol, weiss: string) {
  const offen = symbol.form === "ring";
  return {
    pfad: umriss(symbol.form),
    fuellung: offen ? weiss : symbol.farbe,
    linie: offen ? symbol.farbe : weiss,
    linienbreite: offen ? 3 : 1.5,
    rand: symbol.rand,
  };
}

/** Rastert ein Symbol für MapLibre in doppelter Auflösung. */
export function symbolBild(symbol: KartenSymbol, weiss: string): ImageData | null {
  const faktor = 2;
  const flaeche = document.createElement("canvas");
  flaeche.width = SYMBOLGROESSE * faktor;
  flaeche.height = SYMBOLGROESSE * faktor;
  const stift = flaeche.getContext("2d");
  if (!stift) return null;
  const z = zeichnung(symbol, weiss);
  const pfad = new Path2D(z.pfad);
  stift.scale(faktor, faktor);
  stift.lineJoin = "round";
  if (z.rand) {
    // Weißer Saum außen, damit der dunkle Rand auch auf einem farbigen Hof eigenständig wirkt.
    stift.strokeStyle = weiss;
    stift.lineWidth = z.linienbreite + 8;
    stift.stroke(pfad);
    stift.strokeStyle = z.rand;
    stift.lineWidth = z.linienbreite + 4;
    stift.stroke(pfad);
  }
  stift.fillStyle = z.fuellung;
  stift.fill(pfad);
  stift.strokeStyle = z.linie;
  stift.lineWidth = z.linienbreite;
  stift.stroke(pfad);
  return stift.getImageData(0, 0, flaeche.width, flaeche.height);
}
