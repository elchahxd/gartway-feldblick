import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, setzeCsrf } from "../api/client";
import type { Konto } from "../api/sitzung";
import { ablegen, alleLesen, entfernen, entfernenWenn, lesen, nachtragen } from "./speicher";
import { bewerten, faellig, senden, wartezeit, type Auftrag, type Ergebnis } from "./warteschlange";

/*
 * Arbeitet die Warteschlange eines Kontos ab, eine Aufnahme nach der anderen. Ein Lauf beginnt
 * beim Öffnen, nach jeder Aufnahme, sobald das Gerät wieder online ist, wenn die Seite wieder
 * sichtbar wird und wenn die Wartezeit eines Fehlversuchs abgelaufen ist. Ohne Verbindung wird
 * nichts versucht. Bricht ein Upload ab oder antwortet der Server nicht, wartet die Aufnahme doppelt
 * so lange wie beim letzten Mal, höchstens zwei Minuten.
 *
 * Gezeigt, gesendet und verworfen werden nur Aufnahmen des Kontos, mit dem sie entstanden sind.
 * Aufnahmen anderer Konten bleiben unberührt im Gerät, bis ihr Konto wieder angemeldet ist.
 *
 * Eine verworfene Aufnahme wird nicht mehr hochgeladen. Vor jedem Upload und vor jedem Schreiben
 * prüft der Lauf, ob die Aufnahme noch im Gerät liegt. Verwerfen bricht eine laufende Übertragung
 * ab, auch in einem anderen Fenster. Ist die Datei schon vollständig übertragen, entscheidet der
 * Server, und die Aufnahme lässt sich bis zur Antwort nicht verwerfen. Verlässt man die Seite oder
 * wechselt das Konto, endet der Lauf mit seiner Übertragung.
 */

export interface Erledigt {
  id: string;
  kontoId: string;
  erhebungId: string;
  name: string;
  ergebnis: Ergebnis;
  /* Probefläche, der der Server das Foto zugeordnet hat, sobald bekannt */
  flaecheId: string | null;
  wiederholt: boolean;
}

export interface Schlange {
  bereit: boolean;
  auftraege: Auftrag[];
  /* Laufende Übertragungen in diesem und in anderen Fenstern mit ihrem Anteil von 0 bis 1 */
  uebertragungen: ReadonlyMap<string, number>;
  erledigt: Erledigt[];
  online: boolean;
  anmeldungNoetig: boolean;
  hinzufuegen: (auftrag: Auftrag) => Promise<void>;
  jetztSenden: () => void;
  erneut: (id: string) => Promise<void>;
  verwerfen: (id: string) => Promise<void>;
}

/* Nachrichten zwischen Fenstern derselben Anwendung */
type Nachricht =
  | { art: "sendet"; id: string; anteil: number }
  | { art: "beendet"; id: string }
  | { art: "hochgeladen"; id: string }
  | { art: "verworfen"; id: string };

const KANAL = "feldblick-feld";
/* Meldet ein anderes Fenster so lange nichts, gilt seine Übertragung als beendet. */
const FREMD_GILT_MS = 50_000;

/* Ist die Datei vollständig übertragen, lässt sich die Übertragung nicht mehr verwerfen. */
export function verwerfbar(anteil: number | undefined): boolean {
  return anteil === undefined || anteil < 1;
}

function geordnet(liste: Auftrag[]): Auftrag[] {
  return [...liste].sort((a, b) => a.aufgenommen.localeCompare(b.aufgenommen));
}

export function useWarteschlange(kontoId: string | null, gesendet: () => void): Schlange {
  const [bereit, setzeBereit] = useState(false);
  const [auftraege, setzeAuftraege] = useState<Auftrag[]>([]);
  const [uebertragungen, setzeUebertragungen] = useState<ReadonlyMap<string, number>>(new Map());
  const [erledigt, setzeErledigt] = useState<Erledigt[]>([]);
  const [online, setzeOnline] = useState(() => navigator.onLine);
  // Konto, für das eine neue Anmeldung nötig ist. Ein anderes Konto beginnt ohne diesen Hinweis.
  const [anmeldungFuer, setzeAnmeldungFuer] = useState<string | null>(null);
  const liste = useRef<Auftrag[]>([]);
  const konto = useRef(kontoId);
  // Jeder Abbau und jeder Kontowechsel beginnt eine neue Generation, ältere Läufe enden dann.
  const generation = useRef(0);
  const lebt = useRef(false);
  const laeuft = useRef(false);
  const anmeldung = useRef(false);
  const wecker = useRef<number | null>(null);
  const nachricht = useRef(gesendet);
  const lauf = useRef<() => Promise<void>>(async () => undefined);
  const kanal = useRef<BroadcastChannel | null>(null);
  const eigene = useRef<{ id: string; anteil: number; abbruch: AbortController } | null>(null);
  const fremde = useRef(new Map<string, { anteil: number; frist: number }>());
  const verworfen = useRef(new Set<string>());

  const setzeListe = useCallback((neu: Auftrag[]) => {
    liste.current = geordnet(neu);
    setzeAuftraege(liste.current);
  }, []);

  const weg = useCallback(
    (id: string) => {
      if (liste.current.some((a) => a.id === id)) setzeListe(liste.current.filter((a) => a.id !== id));
    },
    [setzeListe],
  );

  const uebertragungenZeigen = useCallback(() => {
    const alle = new Map<string, number>();
    for (const [id, eintrag] of fremde.current) alle.set(id, eintrag.anteil);
    if (eigene.current) alle.set(eigene.current.id, eigene.current.anteil);
    setzeUebertragungen(alle);
  }, []);

  const fremdSetzen = useCallback(
    (id: string, anteil: number | null) => {
      const alt = fremde.current.get(id);
      if (alt) window.clearTimeout(alt.frist);
      if (anteil === null) {
        fremde.current.delete(id);
      } else {
        const frist = window.setTimeout(() => {
          fremde.current.delete(id);
          uebertragungenZeigen();
        }, FREMD_GILT_MS);
        fremde.current.set(id, { anteil, frist });
      }
      uebertragungenZeigen();
    },
    [uebertragungenZeigen],
  );

  const melden = useCallback((inhalt: Nachricht) => {
    try {
      kanal.current?.postMessage(inhalt);
    } catch {
      /* Ein geschlossener Kanal meldet nichts mehr. */
    }
  }, []);

  // Schreibt eine Änderung nur, wenn die Aufnahme noch im Gerät liegt. Sonst verschwindet sie auch hier.
  const nachtragenOderWeg = useCallback(
    async (auftrag: Auftrag): Promise<boolean> => {
      if (verworfen.current.has(auftrag.id) || !(await nachtragen(auftrag))) {
        weg(auftrag.id);
        return false;
      }
      setzeListe([...liste.current.filter((a) => a.id !== auftrag.id), auftrag]);
      return true;
    },
    [setzeListe, weg],
  );

  const planen = useCallback(() => {
    if (wecker.current !== null) window.clearTimeout(wecker.current);
    wecker.current = null;
    if (!lebt.current || anmeldung.current || !konto.current) return;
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
      const meine = generation.current;
      const gilt = () => lebt.current && generation.current === meine && konto.current === kontoJetzt;
      if (!lebt.current || laeuft.current || !kontoJetzt || !navigator.onLine) return;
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
          if (!gilt()) return;
          if (!sitzung || sitzung.id !== kontoJetzt) {
            anmeldung.current = true;
            setzeAnmeldungFuer(kontoJetzt);
            return;
          }
          csrf = sitzung.csrf_token;
          setzeCsrf(csrf);
          anmeldung.current = false;
          setzeAnmeldungFuer(null);
        } catch {
          // Ohne Antwort zur Sitzung wartet jede fällige Aufnahme wie nach einem abgebrochenen Upload.
          for (const auftrag of faellig(liste.current, kontoJetzt, Date.now())) {
            if (!gilt()) return;
            const versuche = auftrag.versuche + 1;
            await nachtragenOderWeg({ ...auftrag, versuche, naechsterVersuch: Date.now() + wartezeit(versuche) });
          }
          return;
        }
        for (;;) {
          if (!gilt()) break;
          const [auftrag] = faellig(liste.current, kontoJetzt, Date.now());
          if (!auftrag) break;
          // Verworfen, vielleicht in einem anderen Fenster: nicht mehr senden.
          const gespeichert = await lesen<Auftrag>(auftrag.id);
          if (!gilt()) break;
          if (!gespeichert || gespeichert.kontoId !== kontoJetzt || verworfen.current.has(auftrag.id)) {
            weg(auftrag.id);
            continue;
          }
          const abbruch = new AbortController();
          eigene.current = { id: auftrag.id, anteil: 0, abbruch };
          uebertragungenZeigen();
          melden({ art: "sendet", id: auftrag.id, anteil: 0 });
          const antwort = await senden(
            auftrag,
            csrf,
            (anteil) => {
              if (eigene.current?.id !== auftrag.id) return;
              eigene.current.anteil = anteil;
              uebertragungenZeigen();
              melden({ art: "sendet", id: auftrag.id, anteil });
            },
            abbruch.signal,
          );
          eigene.current = null;
          uebertragungenZeigen();
          melden({ art: "beendet", id: auftrag.id });
          const bewertung = bewerten(antwort.status, antwort.code);
          if (bewertung === "fertig") {
            await entfernen(auftrag.id);
            melden({ art: "hochgeladen", id: auftrag.id });
            weg(auftrag.id);
            const [ergebnis] = antwort.ergebnisse;
            if (ergebnis && gilt()) {
              setzeErledigt((alt) => [
                {
                  id: auftrag.id,
                  kontoId: kontoJetzt,
                  erhebungId: auftrag.erhebungId,
                  name: auftrag.name,
                  ergebnis,
                  flaecheId: null,
                  wiederholt: antwort.wiederholt,
                },
                ...alt,
              ]);
              const fotoId = ergebnis.photo_id ?? ergebnis.duplicate_of;
              if (fotoId) zuordnungNachtragen(auftrag.id, fotoId);
            }
            nachricht.current();
            continue;
          }
          // Abgebrochen, weil die Seite endet, das Konto wechselt oder die Aufnahme verworfen ist.
          if (!gilt()) break;
          if (verworfen.current.has(auftrag.id)) {
            weg(auftrag.id);
            continue;
          }
          if (bewertung === "wiederholen") {
            const versuche = auftrag.versuche + 1;
            await nachtragenOderWeg({ ...auftrag, versuche, naechsterVersuch: Date.now() + wartezeit(versuche), meldung: antwort.meldung });
            break;
          }
          if (bewertung === "anmeldung") {
            anmeldung.current = true;
            setzeAnmeldungFuer(kontoJetzt);
            break;
          }
          await nachtragenOderWeg({ ...auftrag, zustand: "fehler", meldung: antwort.meldung });
        }
      } finally {
        laeuft.current = false;
        planen();
      }
    };
  }, [planen, nachtragenOderWeg, weg, melden, uebertragungenZeigen, zuordnungNachtragen]);

  useEffect(() => {
    nachricht.current = gesendet;
  }, [gesendet]);

  // Nachrichten anderer Fenster derselben Anwendung
  useEffect(() => {
    if (typeof BroadcastChannel !== "function") return;
    const offen = new BroadcastChannel(KANAL);
    kanal.current = offen;
    offen.onmessage = (ereignis: MessageEvent<Nachricht>) => {
      const inhalt = ereignis.data;
      if (inhalt.art === "sendet") {
        if (liste.current.some((a) => a.id === inhalt.id)) fremdSetzen(inhalt.id, inhalt.anteil);
      } else if (inhalt.art === "beendet") {
        if (fremde.current.has(inhalt.id)) fremdSetzen(inhalt.id, null);
      } else if (inhalt.art === "hochgeladen") {
        if (fremde.current.has(inhalt.id)) fremdSetzen(inhalt.id, null);
        weg(inhalt.id);
      } else if (inhalt.art === "verworfen") {
        verworfen.current.add(inhalt.id);
        const laufend = eigene.current;
        if (laufend?.id === inhalt.id && verwerfbar(laufend.anteil)) laufend.abbruch.abort();
        if (fremde.current.has(inhalt.id)) fremdSetzen(inhalt.id, null);
        weg(inhalt.id);
      }
    };
    return () => {
      offen.close();
      if (kanal.current === offen) kanal.current = null;
    };
  }, [fremdSetzen, weg]);

  // Jedes Konto sieht nur seine eigenen Aufnahmen. Ein Wechsel und der Abbau beenden den Lauf.
  useEffect(() => {
    let aktuell = true;
    const fremdeJetzt = fremde.current;
    lebt.current = true;
    konto.current = kontoId;
    anmeldung.current = false;
    void alleLesen<Auftrag>().then((gelesen) => {
      if (!aktuell) return;
      setzeListe(kontoId ? gelesen.filter((a) => a.kontoId === kontoId) : []);
      setzeBereit(true);
      void lauf.current();
    });
    return () => {
      aktuell = false;
      lebt.current = false;
      generation.current += 1;
      eigene.current?.abbruch.abort();
      if (wecker.current !== null) window.clearTimeout(wecker.current);
      wecker.current = null;
      for (const eintrag of fremdeJetzt.values()) window.clearTimeout(eintrag.frist);
      fremdeJetzt.clear();
    };
  }, [kontoId, setzeListe]);

  // Nach der Rückkehr der Verbindung zählen die Wartezeiten nicht mehr, alles geht sofort los.
  const sofort = useCallback(async () => {
    const jetzt = Date.now();
    for (const auftrag of liste.current) {
      if (auftrag.zustand === "wartet" && auftrag.naechsterVersuch > jetzt) await nachtragenOderWeg({ ...auftrag, naechsterVersuch: jetzt });
    }
    await lauf.current();
  }, [nachtragenOderWeg]);

  useEffect(() => {
    const an = () => {
      setzeOnline(true);
      void sofort();
    };
    const aus = () => setzeOnline(false);
    // Etwa nach einer Anmeldung in einem anderen Fenster
    const sichtbar = () => {
      if (document.visibilityState === "visible") void lauf.current();
    };
    window.addEventListener("online", an);
    window.addEventListener("offline", aus);
    document.addEventListener("visibilitychange", sichtbar);
    return () => {
      window.removeEventListener("online", an);
      window.removeEventListener("offline", aus);
      document.removeEventListener("visibilitychange", sichtbar);
    };
  }, [sofort]);

  const hinzufuegen = useCallback(
    async (auftrag: Auftrag) => {
      if (!konto.current || auftrag.kontoId !== konto.current) throw new Error("konto");
      await ablegen(auftrag);
      setzeListe([...liste.current.filter((a) => a.id !== auftrag.id), auftrag]);
      // Bitte um dauerhaften Speicher, damit der Browser die Warteschlange nicht räumt.
      void navigator.storage?.persist?.().catch(() => false);
      void lauf.current();
    },
    [setzeListe],
  );

  const erneut = useCallback(
    async (id: string) => {
      const auftrag = liste.current.find((a) => a.id === id && a.kontoId === konto.current);
      if (!auftrag) return;
      if (await nachtragenOderWeg({ ...auftrag, zustand: "wartet", versuche: 0, naechsterVersuch: Date.now(), meldung: null })) {
        await lauf.current();
      }
    },
    [nachtragenOderWeg],
  );

  const verwerfen = useCallback(
    async (id: string) => {
      const kontoJetzt = konto.current;
      if (!kontoJetzt || !liste.current.some((a) => a.id === id && a.kontoId === kontoJetzt)) return;
      const laufend = eigene.current?.id === id ? eigene.current : null;
      if (!verwerfbar(laufend?.anteil) || !verwerfbar(fremde.current.get(id)?.anteil)) return;
      verworfen.current.add(id);
      laufend?.abbruch.abort();
      melden({ art: "verworfen", id });
      await entfernenWenn<Auftrag>(id, (gespeichert) => gespeichert.kontoId === kontoJetzt);
      weg(id);
    },
    [melden, weg],
  );

  // Bis die Ablage nach einem Kontowechsel gelesen ist, bleibt nichts des vorigen Kontos sichtbar.
  const eigeneAuftraege = useMemo(() => auftraege.filter((a) => kontoId !== null && a.kontoId === kontoId), [auftraege, kontoId]);
  const eigeneErledigt = useMemo(() => erledigt.filter((e) => e.kontoId === kontoId), [erledigt, kontoId]);
  const sichtbareUebertragungen = useMemo(
    () => new Map([...uebertragungen].filter(([id]) => eigeneAuftraege.some((a) => a.id === id))),
    [uebertragungen, eigeneAuftraege],
  );

  return {
    bereit,
    auftraege: eigeneAuftraege,
    uebertragungen: sichtbareUebertragungen,
    erledigt: eigeneErledigt,
    online,
    anmeldungNoetig: anmeldungFuer !== null && anmeldungFuer === kontoId,
    hinzufuegen,
    jetztSenden: () => void sofort(),
    erneut,
    verwerfen,
  };
}
