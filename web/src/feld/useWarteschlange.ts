import { useCallback, useEffect, useRef, useState } from "react";
import { api, setzeCsrf } from "../api/client";
import type { Konto } from "../api/sitzung";
import { ablegen, alleLesen, entfernen } from "./speicher";
import { bewerten, faellig, senden, wartezeit, type Auftrag, type Ergebnis } from "./warteschlange";

/*
 * Arbeitet die Warteschlange ab, eine Aufnahme nach der anderen. Ein Lauf beginnt beim Öffnen,
 * nach jeder Aufnahme, sobald das Gerät wieder online ist, und wenn die Wartezeit eines
 * Fehlversuchs abgelaufen ist. Ohne Verbindung wird nichts versucht. Bricht ein Upload ab, wartet
 * die Aufnahme doppelt so lange wie beim letzten Mal, höchstens zwei Minuten.
 */

export interface Erledigt {
  id: string;
  name: string;
  ergebnis: Ergebnis;
  /* Probefläche, der der Server das Foto zugeordnet hat, sobald bekannt */
  flaecheId: string | null;
  wiederholt: boolean;
}

export interface Schlange {
  bereit: boolean;
  auftraege: Auftrag[];
  aktiv: { id: string; anteil: number } | null;
  erledigt: Erledigt[];
  online: boolean;
  anmeldungNoetig: boolean;
  hinzufuegen: (auftrag: Auftrag) => Promise<void>;
  jetztSenden: () => void;
  erneut: (id: string) => Promise<void>;
  verwerfen: (id: string) => Promise<void>;
}

function geordnet(liste: Auftrag[]): Auftrag[] {
  return [...liste].sort((a, b) => a.aufgenommen.localeCompare(b.aufgenommen));
}

export function useWarteschlange(kontoId: string | null, gesendet: () => void): Schlange {
  const [bereit, setzeBereit] = useState(false);
  const [auftraege, setzeAuftraege] = useState<Auftrag[]>([]);
  const [aktiv, setzeAktiv] = useState<{ id: string; anteil: number } | null>(null);
  const [erledigt, setzeErledigt] = useState<Erledigt[]>([]);
  const [online, setzeOnline] = useState(() => navigator.onLine);
  // Konto, für das eine neue Anmeldung nötig ist. Ein anderes Konto beginnt ohne diesen Hinweis.
  const [anmeldungFuer, setzeAnmeldungFuer] = useState<string | null>(null);
  const liste = useRef<Auftrag[]>([]);
  const konto = useRef(kontoId);
  const laeuft = useRef(false);
  const anmeldung = useRef(false);
  const wecker = useRef<number | null>(null);
  const nachricht = useRef(gesendet);
  const lauf = useRef<() => Promise<void>>(async () => undefined);

  const setzeListe = useCallback((neu: Auftrag[]) => {
    liste.current = geordnet(neu);
    setzeAuftraege(liste.current);
  }, []);

  const speichern = useCallback(
    async (auftrag: Auftrag) => {
      await ablegen(auftrag);
      setzeListe([...liste.current.filter((a) => a.id !== auftrag.id), auftrag]);
    },
    [setzeListe],
  );

  const planen = useCallback(() => {
    if (wecker.current !== null) window.clearTimeout(wecker.current);
    wecker.current = null;
    if (anmeldung.current || !konto.current) return;
    const zeiten = liste.current
      .filter((a) => a.zustand === "wartet" && a.kontoId === konto.current)
      .map((a) => a.naechsterVersuch);
    if (!zeiten.length) return;
    const warten = Math.max(0, Math.min(...zeiten) - Date.now());
    wecker.current = window.setTimeout(() => void lauf.current(), warten);
  }, []);

  const zuordnungNachtragen = useCallback((id: string, fotoId: string) => {
    api<{ plot_id: string | null }>(`/api/v1/photos/${fotoId}`)
      .then((foto) => setzeErledigt((alt) => alt.map((e) => (e.id === id ? { ...e, flaecheId: foto.plot_id } : e))))
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    lauf.current = async () => {
      const kontoJetzt = konto.current;
      if (laeuft.current || !kontoJetzt || !navigator.onLine) return;
      if (!faellig(liste.current, kontoJetzt, Date.now()).length) {
        planen();
        return;
      }
      laeuft.current = true;
      try {
        // Die Sitzung wird vor jedem Lauf geprüft, das liefert auch ein frisches CSRF-Token.
        let csrf: string | null;
        try {
          const sitzung = await api<Konto | null>("/api/v1/interface/session");
          if (!sitzung || sitzung.id !== kontoJetzt) {
            anmeldung.current = true;
            setzeAnmeldungFuer(kontoJetzt);
            return;
          }
          csrf = sitzung.csrf_token;
          setzeCsrf(csrf);
          setzeAnmeldungFuer(null);
        } catch {
          for (const auftrag of faellig(liste.current, kontoJetzt, Date.now())) {
            await speichern({ ...auftrag, naechsterVersuch: Date.now() + wartezeit(auftrag.versuche + 1), versuche: auftrag.versuche + 1 });
          }
          return;
        }
        for (;;) {
          const [auftrag] = faellig(liste.current, kontoJetzt, Date.now());
          if (!auftrag) break;
          setzeAktiv({ id: auftrag.id, anteil: 0 });
          const antwort = await senden(auftrag, csrf, (anteil) => setzeAktiv({ id: auftrag.id, anteil }));
          setzeAktiv(null);
          const bewertung = bewerten(antwort.status, antwort.code);
          if (bewertung === "fertig") {
            await entfernen(auftrag.id);
            setzeListe(liste.current.filter((a) => a.id !== auftrag.id));
            const [ergebnis] = antwort.ergebnisse;
            if (ergebnis) {
              setzeErledigt((alt) => [
                { id: auftrag.id, name: auftrag.name, ergebnis, flaecheId: null, wiederholt: antwort.wiederholt },
                ...alt,
              ]);
              const fotoId = ergebnis.photo_id ?? ergebnis.duplicate_of;
              if (fotoId) zuordnungNachtragen(auftrag.id, fotoId);
            }
            nachricht.current();
            continue;
          }
          if (bewertung === "wiederholen") {
            const versuche = auftrag.versuche + 1;
            await speichern({ ...auftrag, versuche, naechsterVersuch: Date.now() + wartezeit(versuche), meldung: antwort.meldung });
            break;
          }
          if (bewertung === "anmeldung") {
            anmeldung.current = true;
            setzeAnmeldungFuer(kontoJetzt);
            break;
          }
          await speichern({ ...auftrag, zustand: "fehler", meldung: antwort.meldung });
        }
      } finally {
        laeuft.current = false;
        planen();
      }
    };
  }, [planen, speichern, setzeListe, zuordnungNachtragen]);

  useEffect(() => {
    nachricht.current = gesendet;
  }, [gesendet]);

  useEffect(() => {
    konto.current = kontoId;
    anmeldung.current = false;
    void lauf.current();
  }, [kontoId]);

  useEffect(() => {
    let aktuell = true;
    void alleLesen<Auftrag>().then((gelesen) => {
      if (!aktuell) return;
      setzeListe(gelesen);
      setzeBereit(true);
      void lauf.current();
    });
    return () => {
      aktuell = false;
    };
  }, [setzeListe]);

  // Nach der Rückkehr der Verbindung zählen die Wartezeiten nicht mehr, alles geht sofort los.
  const sofort = useCallback(async () => {
    const jetzt = Date.now();
    for (const auftrag of liste.current) {
      if (auftrag.zustand === "wartet" && auftrag.naechsterVersuch > jetzt) await speichern({ ...auftrag, naechsterVersuch: jetzt });
    }
    await lauf.current();
  }, [speichern]);

  useEffect(() => {
    const an = () => {
      setzeOnline(true);
      void sofort();
    };
    const aus = () => setzeOnline(false);
    window.addEventListener("online", an);
    window.addEventListener("offline", aus);
    return () => {
      window.removeEventListener("online", an);
      window.removeEventListener("offline", aus);
      if (wecker.current !== null) window.clearTimeout(wecker.current);
    };
  }, [sofort]);

  const hinzufuegen = useCallback(
    async (auftrag: Auftrag) => {
      await speichern(auftrag);
      // Bitte um dauerhaften Speicher, damit der Browser die Warteschlange nicht räumt.
      void navigator.storage?.persist?.().catch(() => false);
      void lauf.current();
    },
    [speichern],
  );

  const erneut = useCallback(
    async (id: string) => {
      const auftrag = liste.current.find((a) => a.id === id);
      if (!auftrag) return;
      await speichern({ ...auftrag, zustand: "wartet", versuche: 0, naechsterVersuch: Date.now(), meldung: null });
      await lauf.current();
    },
    [speichern],
  );

  const verwerfen = useCallback(
    async (id: string) => {
      await entfernen(id);
      setzeListe(liste.current.filter((a) => a.id !== id));
    },
    [setzeListe],
  );

  return {
    bereit,
    auftraege,
    aktiv,
    erledigt,
    online,
    anmeldungNoetig: anmeldungFuer !== null && anmeldungFuer === kontoId,
    hinzufuegen,
    jetztSenden: () => void sofort(),
    erneut,
    verwerfen,
  };
}
