/*
 * Führt Prüfungen in festen Zeitzonen aus, unabhängig von der Zeitzone des Rechners. Node liest
 * `TZ` bei jeder Änderung neu, für Date und Intl gleichermaßen.
 */

export const ZONEN = ["Europe/Berlin", "America/New_York", "Pacific/Auckland", "UTC"] as const;

export function inZone(zone: string, pruefen: () => void): void {
  const vorher = process.env.TZ;
  process.env.TZ = zone;
  try {
    pruefen();
  } finally {
    if (vorher === undefined) delete process.env.TZ;
    else process.env.TZ = vorher;
  }
}

export function inZonen(pruefen: (zone: string) => void): void {
  for (const zone of ZONEN) inZone(zone, () => pruefen(zone));
}
