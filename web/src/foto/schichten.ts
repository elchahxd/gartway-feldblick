import type { Schluessel } from "../i18n";
import { datenfarbe } from "../karte/farben";
import type { Bildschicht, Markenschicht, Rahmenlegende } from "./Bildbetrachter";
import type { Markierung, Region, Struktur } from "./typen";

/* Ebenen über dem Foto, gemeinsam für Fotoansicht und Begutachtung. */

export type Ebenenstand = Record<string, { sichtbar: boolean; deckkraft: number }>;

/* Ebenen mit Rahmen der Erkennung. Ohne eigene Wahl zeigt die Fotoansicht sie nur im Reiter Zählung. */
export const RAHMEN_EBENEN = ["erkennungen", "kronen"] as const;

export const START_EBENEN: Ebenenstand = {
  pca: { sichtbar: false, deckkraft: 0.8 },
  varimax: { sichtbar: false, deckkraft: 0.8 },
  clusters: { sichtbar: false, deckkraft: 0.6 },
  erkennungen: { sichtbar: true, deckkraft: 1 },
  kronen: { sichtbar: true, deckkraft: 1 },
  ausschnitte: { sichtbar: true, deckkraft: 1 },
};

// Orange, Himmelblau und Blaugrün bleiben paarweise auch bei Farbsehschwäche unterscheidbar.
const MARKENFARBE: Record<string, string> = { bluete: "daten-2", insekt: "daten-5", krone: "daten-3" };

/* Farbe der Rahmen einer Gruppe im Foto, auch für die Legende in der Zählung. */
export function markenfarbe(gruppe: string | null | undefined): string {
  return datenfarbe(MARKENFARBE[gruppe ?? ""] ?? "daten-4");
}

type Uebersetzer = (schluessel: Schluessel) => string;

/*
 * Clusterkarte zuerst, sie trägt die Farben der Clusterliste und erscheint mit Legende. Die
 * Merkmalskarten sind Falschfarben ohne feste Bedeutung und tragen dazu einen Hinweis.
 */
export function strukturSchichten(
  struktur: Struktur | undefined,
  ebenen: Ebenenstand,
  t: Uebersetzer,
  clustername: (cluster: Struktur["clusters"][number]) => string,
): Bildschicht[] {
  if (!struktur) return [];
  return (["clusters", "pca", "varimax"] as const)
    .filter((rolle) => struktur.files[rolle])
    .map((rolle) => ({
      id: rolle,
      name: t(`foto.schicht.${rolle}` as Schluessel),
      url: struktur.files[rolle] as string,
      sichtbar: ebenen[rolle]?.sichtbar ?? false,
      deckkraft: ebenen[rolle]?.deckkraft ?? 0.8,
      pixelig: rolle === "clusters",
      ...(rolle === "clusters"
        ? { legende: struktur.clusters.map((c) => ({ farbe: c.color, text: clustername(c) })) }
        : { hinweis: t("foto.schicht.falschfarben") }),
    }));
}

/*
 * Erkennungen und Kronen als Rahmen. Verworfene Markierungen fehlen. Mit `alle` erscheinen auch
 * Markierungen unter der Anzeigeschwelle, wie die Begutachtung sie braucht.
 */
export function markierungsSchichten(
  markierungen: Markierung[],
  ebenen: Ebenenstand,
  beschriftung: (m: Markierung) => string,
  t: Uebersetzer,
  optionen: { gewaehlt?: string | null; alle?: boolean } = {},
): Markenschicht[] {
  const sichtbar = markierungen.filter((m) => (optionen.alle || m.above_threshold) && m.status !== "REJECTED");
  // Die Clusterpalette lässt die Farben der Rahmen aus, deshalb behalten Rahmen ihre Farbe auch
  // über der Clusterkarte, und jede Farbe hat auf der Fotoseite nur eine Bedeutung.
  const zuMarke = (m: Markierung) => ({
    id: m.id,
    box: m.bbox,
    farbe: markenfarbe(m.group),
    titel: beschriftung(m),
    schwach: (m.probability ?? 1) < 0.5,
    gewaehlt: m.id === optionen.gewaehlt,
  });
  const stand = (id: string) => ebenen[id] ?? { sichtbar: true, deckkraft: 1 };
  const legende = (gruppe: Markierung[]) => {
    // Zählungen nach Vorlagen tragen den Namen der Vorlage als Gruppe.
    const vorlagen = new Set(gruppe.filter((m) => m.object_set?.startsWith("vorlage:")).map((m) => m.group ?? ""));
    const eintraege: Rahmenlegende[] = [...new Set(gruppe.map((m) => m.group ?? ""))].map((g) => ({
      farbe: markenfarbe(g),
      text: vorlagen.has(g) && g ? g : t(`markengruppe.${MARKENFARBE[g] ? g : "andere"}` as Schluessel),
    }));
    // Schwache Markierungen sind gestrichelt. Die Legende zeigt das in der Farbe der ersten schwachen
    // Markierung, so wie der Rahmen auf dem Foto aussieht.
    const schwach = gruppe.find((m) => (m.probability ?? 1) < 0.5);
    if (schwach) eintraege.push({ farbe: markenfarbe(schwach.group), text: t("foto.unterHaelfte"), gestrichelt: true });
    return eintraege;
  };
  const kronen = sichtbar.filter((m) => m.object_set === "kronen");
  const erkennungen = sichtbar.filter((m) => m.object_set !== "kronen");
  const liste: Markenschicht[] = [];
  if (erkennungen.length)
    liste.push({
      id: "erkennungen",
      name: t("foto.schicht.erkennungen"),
      ...stand("erkennungen"),
      marken: erkennungen.map(zuMarke),
      legende: legende(erkennungen),
    });
  if (kronen.length)
    liste.push({ id: "kronen", name: t("foto.schicht.kronen"), ...stand("kronen"), marken: kronen.map(zuMarke), legende: legende(kronen) });
  return liste;
}

/* Beispiele einer neuen Vorlage, nummeriert und in eigener Farbe, solange sie nicht gespeichert ist. */
export function beispielSchicht(
  beispiele: Region[],
  t: (schluessel: Schluessel, werte?: Record<string, string | number>) => string,
): Markenschicht {
  const farbe = datenfarbe("daten-7");
  return {
    id: "beispiele",
    name: t("vorlage.schicht"),
    sichtbar: true,
    deckkraft: 1,
    marken: beispiele.map((r, i) => ({
      id: `beispiel-${i}`,
      box: [r.x0, r.y0, r.x1, r.y1],
      farbe,
      titel: t("vorlage.schichtBeispiel", { nr: i + 1 }),
    })),
    legende: [{ farbe, text: t("vorlage.schicht") }],
  };
}
