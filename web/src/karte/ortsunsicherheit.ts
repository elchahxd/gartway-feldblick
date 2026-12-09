/*
 * Große Ortsunsicherheit eines Fotos. Ab der Schwelle steht der Punkt auf der Karte nicht mehr
 * für einen Ort im Gelände, sondern für ein Gebiet, weil die Quelle den Ort verallgemeinert hat
 * oder die Ortung grob war. Die Karte zeigt dann beim Auswählen den Kreis der Unsicherheit, und
 * die Angaben zum Foto nennen den Halbmesser.
 */

import type { Uebersetzung } from "../i18n";
import type { Umfang } from "./Karte";

/* Halbmesser in Metern, ab dem ein Ort als verallgemeinert oder ungenau gilt. */
export const GROB_AB_M = 100;

const ERDRADIUS_M = 6_371_008.8;
const GRAD = Math.PI / 180;

export function istGrob(genauigkeit: number | null | undefined): genauigkeit is number {
  return typeof genauigkeit === "number" && Number.isFinite(genauigkeit) && genauigkeit >= GROB_AB_M;
}

/* Halbmesser gerundet für die Anzeige. Ab einem Kilometer steht er in Kilometern mit höchstens
   einer Nachkommastelle, darunter in Metern auf zehn Meter gerundet. */
export function spanne(meter: number): { wert: number; einheit: "m" | "km" } {
  const zehner = Math.round(meter / 10) * 10;
  if (zehner < 1000) return { wert: zehner, einheit: "m" };
  const km = meter / 1000;
  return { wert: km >= 10 ? Math.round(km) : Math.round(km * 10) / 10, einheit: "km" };
}

/* Herkunft des Orts, bei der die Quelle selbst den Ort verallgemeinert hat. */
export function istVerallgemeinert(herkunft: string | null | undefined): boolean {
  return herkunft === "IMPORT";
}

/* Hinweis zum Ort eines Fotos mit großer Unsicherheit, sonst null. Hat die Quelle den Ort
   verallgemeinert, sagt der Hinweis das. Jede andere grobe Angabe heißt ungenau. */
export function ortshinweis(
  sprache: Pick<Uebersetzung, "t" | "zahl">,
  genauigkeit: number | null | undefined,
  herkunft: string | null | undefined,
): string | null {
  if (!istGrob(genauigkeit)) return null;
  const { wert, einheit } = spanne(genauigkeit);
  const text = `${sprache.zahl(wert, Number.isInteger(wert) ? 0 : 1)} ${einheit}`;
  return sprache.t(istVerallgemeinert(herkunft) ? "ort.verallgemeinert" : "ort.ungenau", { spanne: text });
}

/* Punkt in Entfernung und Richtung auf der Kugel. */
function ziel(lon: number, lat: number, meter: number, richtung: number): [number, number] {
  const winkel = meter / ERDRADIUS_M;
  const breite = lat * GRAD;
  const sinus = Math.sin(breite) * Math.cos(winkel) + Math.cos(breite) * Math.sin(winkel) * Math.cos(richtung);
  const neueBreite = Math.asin(Math.min(1, Math.max(-1, sinus)));
  const laenge =
    lon * GRAD +
    Math.atan2(Math.sin(richtung) * Math.sin(winkel) * Math.cos(breite), Math.cos(winkel) - Math.sin(breite) * Math.sin(neueBreite));
  return [((laenge / GRAD + 540) % 360) - 180, neueBreite / GRAD];
}

/* Kreis um einen Ort als Polygon, mit dem Halbmesser in Metern am Boden. */
export function kreis(lon: number, lat: number, meter: number, ecken = 72): GeoJSON.Feature<GeoJSON.Polygon> {
  const ring: [number, number][] = [];
  for (let i = 0; i < ecken; i += 1) ring.push(ziel(lon, lat, meter, (2 * Math.PI * i) / ecken));
  const erster = ring[0];
  if (erster) ring.push(erster);
  return { type: "Feature", properties: { radius_m: meter }, geometry: { type: "Polygon", coordinates: [ring] } };
}

/* Umfang des Kreises als West, Süd, Ost, Nord. */
export function kreisUmfang(lon: number, lat: number, meter: number): Umfang {
  const nord = ziel(lon, lat, meter, 0)[1];
  const sued = ziel(lon, lat, meter, Math.PI)[1];
  const ost = ziel(lon, lat, meter, Math.PI / 2)[0];
  const west = ziel(lon, lat, meter, -Math.PI / 2)[0];
  return [west, sued, ost, nord];
}

export interface OrtMitGenauigkeit {
  lon: number;
  lat: number;
  genauigkeit: number | null | undefined;
}

/* Umfang aller Orte. Ein grober Ort zählt mit seinem ganzen Kreis, damit die Karte nicht auf
   einen Punkt zoomt, der nur für ein Gebiet steht. */
export function umfangDerOrte(orte: OrtMitGenauigkeit[]): Umfang | null {
  let umfang: Umfang | null = null;
  for (const ort of orte) {
    const teil: Umfang = istGrob(ort.genauigkeit) ? kreisUmfang(ort.lon, ort.lat, ort.genauigkeit) : [ort.lon, ort.lat, ort.lon, ort.lat];
    umfang = umfang
      ? [Math.min(umfang[0], teil[0]), Math.min(umfang[1], teil[1]), Math.max(umfang[2], teil[2]), Math.max(umfang[3], teil[3])]
      : teil;
  }
  return umfang;
}

/* Liegt der innere Umfang ganz im äußeren. */
export function umschliesst(aussen: Umfang, innen: Umfang): boolean {
  return aussen[0] <= innen[0] && aussen[1] <= innen[1] && aussen[2] >= innen[2] && aussen[3] >= innen[3];
}
