import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

/*
 * Brotkrumen mit Namen aus den Daten (Projekt, Erhebung, Foto). Seiten melden ihren Teil des
 * Pfads an, der Rahmen zeigt ihn nach den festen Titeln der Routen.
 */
export interface Krume {
  text: string;
  ziel?: string;
}

interface PfadWert {
  krumen: Krume[];
  setzen: (krumen: Krume[]) => void;
}

const Kontext = createContext<PfadWert>({ krumen: [], setzen: () => undefined });

export function PfadAnbieter({ children }: { children: ReactNode }) {
  const [krumen, setzen] = useState<Krume[]>([]);
  const wert = useMemo(() => ({ krumen, setzen }), [krumen]);
  return <Kontext.Provider value={wert}>{children}</Kontext.Provider>;
}

/* Krumen ohne Text, etwa solange der Name noch lädt, erscheinen nicht. */
export function usePfad(): Krume[] {
  return useContext(Kontext).krumen.filter((k) => k.text);
}

export function useBrotkrumen(krumen: Krume[]): void {
  const { setzen } = useContext(Kontext);
  const schluessel = JSON.stringify(krumen);
  useEffect(() => {
    setzen(JSON.parse(schluessel) as Krume[]);
    return () => setzen([]);
  }, [schluessel, setzen]);
}
