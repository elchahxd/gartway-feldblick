import { useEffect, useState } from "react";

export type Kopierstand = "bereit" | "kopiert" | "fehler";

/* Kopiert Text in die Zwischenablage. Der Stand fällt nach kurzer Zeit auf „bereit“ zurück. */
export function useKopieren(): [Kopierstand, (text: string) => void] {
  const [stand, setzeStand] = useState<Kopierstand>("bereit");
  useEffect(() => {
    if (stand === "bereit") return;
    const zeitgeber = window.setTimeout(() => setzeStand("bereit"), 2400);
    return () => window.clearTimeout(zeitgeber);
  }, [stand]);
  const kopieren = (text: string) => {
    if (!navigator.clipboard) {
      setzeStand("fehler");
      return;
    }
    navigator.clipboard.writeText(text).then(
      () => setzeStand("kopiert"),
      () => setzeStand("fehler"),
    );
  };
  return [stand, kopieren];
}
