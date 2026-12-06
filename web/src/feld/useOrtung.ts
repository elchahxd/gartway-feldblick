import { useEffect, useState } from "react";
import type { Aufnahmeort } from "./warteschlange";

/*
 * Ortung des Geräts, solange der Feldmodus offen ist. Der Browser fragt beim ersten Mal um
 * Erlaubnis. Der jüngste Ort gilt für die nächste Aufnahme, mit seiner Genauigkeit in Metern.
 */

export type Ortung =
  | { zustand: "sucht"; ort: null }
  | { zustand: "bereit"; ort: Aufnahmeort }
  | { zustand: "verweigert" | "fehlt"; ort: null };

export function useOrtung(): Ortung {
  const [ortung, setzeOrtung] = useState<Ortung>(() =>
    "geolocation" in navigator ? { zustand: "sucht", ort: null } : { zustand: "fehlt", ort: null },
  );
  useEffect(() => {
    if (!("geolocation" in navigator)) return;
    const kennung = navigator.geolocation.watchPosition(
      (lage) =>
        setzeOrtung({
          zustand: "bereit",
          ort: {
            lat: lage.coords.latitude,
            lon: lage.coords.longitude,
            genauigkeit: Number.isFinite(lage.coords.accuracy) ? Math.round(lage.coords.accuracy * 10) / 10 : null,
            zeit: new Date(lage.timestamp || Date.now()).toISOString(),
          },
        }),
      (fehler) => {
        // Eine Zeitüberschreitung lässt die Suche weiterlaufen, der letzte Ort bleibt.
        if (fehler.code === fehler.PERMISSION_DENIED) setzeOrtung({ zustand: "verweigert", ort: null });
        else if (fehler.code === fehler.POSITION_UNAVAILABLE) setzeOrtung((alt) => (alt.ort ? alt : { zustand: "sucht", ort: null }));
      },
      { enableHighAccuracy: true, maximumAge: 10_000, timeout: 60_000 },
    );
    return () => navigator.geolocation.clearWatch(kennung);
  }, []);
  return ortung;
}
