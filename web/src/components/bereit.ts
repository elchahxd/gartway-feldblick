import { useEffect, useState } from "react";
import type { Schluessel } from "../i18n";

/* Aktuelle Zeit, im angegebenen Takt neu, für Countdown, laufende Kosten und erwartete Bereitschaft. */
export function useJetzt(aktiv: boolean, takt = 1000): number {
  const [jetzt, setzeJetzt] = useState(() => Date.now());
  useEffect(() => {
    if (!aktiv) return;
    const zeitgeber = window.setInterval(() => setzeJetzt(Date.now()), takt);
    return () => window.clearInterval(zeitgeber);
  }, [aktiv, takt]);
  return jetzt;
}

/*
 * Erwartete Bereitschaft der GPU als Dauer, wenn sie weniger als zehn Minuten voraus liegt. Eine
 * Uhrzeit in der Minute des Starts sagte nichts. Liegt sie weiter voraus, gibt es keine Dauer, und
 * die Anzeige nennt die Uhrzeit.
 */
export function bereitIn(
  ziel: string,
  jetzt: number,
  t: (schluessel: Schluessel, werte?: Record<string, string | number>) => string,
  zahl: (wert: number) => string,
): string | null {
  const rest = (Date.parse(ziel) - jetzt) / 1000;
  if (!Number.isFinite(rest) || rest >= 600) return null;
  // Unter einer Minute steht keine Sekundenzahl. Kopf und Betriebsseite rechnen mit verschiedenen
  // Bezugszeiten und zeigten sonst zwei Zahlen für denselben Zustand.
  if (rest <= 5) return t("gpu.kuerze");
  if (rest < 60) return t("gpu.unterMinute");
  return t("gpu.etwa", { wert: `${zahl(Math.ceil(rest / 60))} min` });
}
