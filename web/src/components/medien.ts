import { useSyncExternalStore } from "react";

/* Folgt einer Medienabfrage, etwa der Breite des Fensters, und meldet jede Änderung. */
export function useMedien(abfrage: string): boolean {
  return useSyncExternalStore(
    (melden) => {
      const liste = window.matchMedia(abfrage);
      liste.addEventListener("change", melden);
      return () => liste.removeEventListener("change", melden);
    },
    () => window.matchMedia(abfrage).matches,
    () => false,
  );
}

/* Telefone bis 640 Pixel Breite, wie in den Stilen. */
export function useTelefon(): boolean {
  return useMedien("(width < 640px)");
}
