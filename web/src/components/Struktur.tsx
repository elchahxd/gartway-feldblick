import { ArrowDownUp, ArrowDown, ArrowUp, ChevronLeft, ChevronRight, X } from "lucide-react";
import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import { useSprache } from "../i18n";
import { Knopf } from "./Grundbausteine";

/* --- Reiter mit Pfeiltasten nach dem Muster der WAI-ARIA-Praxis ---------------------------- */

export interface ReiterEintrag {
  id: string;
  titel: string;
  zahl?: number;
  inhalt: ReactNode;
}

export function Reiter({
  eintraege,
  aktiv,
  wechsel,
  beschriftung,
}: {
  eintraege: ReiterEintrag[];
  aktiv: string;
  wechsel: (id: string) => void;
  beschriftung: string;
}) {
  const basis = useId();
  const knoepfe = useRef<Record<string, HTMLButtonElement | null>>({});
  const taste = (ereignis: KeyboardEvent<HTMLDivElement>) => {
    const index = eintraege.findIndex((e) => e.id === aktiv);
    let ziel = -1;
    if (ereignis.key === "ArrowRight") ziel = (index + 1) % eintraege.length;
    if (ereignis.key === "ArrowLeft") ziel = (index - 1 + eintraege.length) % eintraege.length;
    if (ereignis.key === "Home") ziel = 0;
    if (ereignis.key === "End") ziel = eintraege.length - 1;
    if (ziel < 0) return;
    const naechster = eintraege[ziel];
    if (!naechster) return;
    ereignis.preventDefault();
    wechsel(naechster.id);
    knoepfe.current[naechster.id]?.focus();
  };
  const leiste = useRef<HTMLDivElement | null>(null);
  const [ueberstand, setzeUeberstand] = useState({ links: false, rechts: false });
  // Passen nicht alle Reiter in die Breite, zeigen Pfeile an den Rändern, dass weitere folgen.
  useEffect(() => {
    const element = leiste.current;
    if (!element) return;
    const messen = () =>
      setzeUeberstand({
        links: element.scrollLeft > 1,
        rechts: element.scrollLeft + element.clientWidth < element.scrollWidth - 1,
      });
    messen();
    element.addEventListener("scroll", messen, { passive: true });
    const beobachter = new ResizeObserver(messen);
    beobachter.observe(element);
    return () => {
      element.removeEventListener("scroll", messen);
      beobachter.disconnect();
    };
  }, [eintraege.length]);
  // Der aktive Reiter rückt in den sichtbaren Bereich, ohne die Seite zu verschieben.
  useEffect(() => {
    const element = leiste.current;
    const knopf = knoepfe.current[aktiv];
    if (!element || !knopf) return;
    const links = knopf.offsetLeft - element.offsetLeft;
    const rechts = links + knopf.offsetWidth;
    if (links < element.scrollLeft + 32) element.scrollLeft = Math.max(0, links - 32);
    else if (rechts > element.scrollLeft + element.clientWidth - 32) element.scrollLeft = rechts - element.clientWidth + 32;
  }, [aktiv]);
  const blaettern = (richtung: number) => {
    const element = leiste.current;
    if (element) element.scrollBy({ left: richtung * element.clientWidth * 0.6, behavior: "smooth" });
  };
  const offen = eintraege.find((e) => e.id === aktiv) ?? eintraege[0];
  if (!offen) return null;
  return (
    <div>
      <div className="reiter-rahmen">
        {ueberstand.links && (
          <button type="button" className="reiter-blaettern" data-seite="links" tabIndex={-1} aria-hidden="true" onClick={() => blaettern(-1)}>
            <ChevronLeft />
          </button>
        )}
        <div ref={leiste} className="reiter-leiste" role="tablist" aria-label={beschriftung} onKeyDown={taste}>
          {eintraege.map((e) => (
            <button
              key={e.id}
              ref={(element) => {
                knoepfe.current[e.id] = element;
              }}
              type="button"
              role="tab"
              id={`${basis}-${e.id}`}
              className="reiter"
              aria-selected={e.id === offen.id}
              aria-controls={`${basis}-${e.id}-inhalt`}
              tabIndex={e.id === offen.id ? 0 : -1}
              onClick={() => wechsel(e.id)}
            >
              {e.titel}
              {/* Das Komma trennt Titel und Zahl im Namen des Reiters, sonst lautet er etwa „Belege10“. */}
              {e.zahl !== undefined && (
                <span className="reiter-zahl">
                  <span className="nur-vorleser">, </span>
                  {e.zahl}
                </span>
              )}
            </button>
          ))}
        </div>
        {ueberstand.rechts && (
          <button type="button" className="reiter-blaettern" data-seite="rechts" tabIndex={-1} aria-hidden="true" onClick={() => blaettern(1)}>
            <ChevronRight />
          </button>
        )}
      </div>
      <div
        role="tabpanel"
        id={`${basis}-${offen.id}-inhalt`}
        aria-labelledby={`${basis}-${offen.id}`}
        className="reiter-inhalt"
        tabIndex={0}
      >
        {offen.inhalt}
      </div>
    </div>
  );
}

/* --- Dialog mit dem nativen Element, Fokus bleibt im Dialog ------------------------------ */

export function Dialog({
  offen,
  schliessen,
  titel,
  children,
  fuss,
}: {
  offen: boolean;
  schliessen: () => void;
  titel: string;
  children: ReactNode;
  fuss?: ReactNode;
}) {
  const { t } = useSprache();
  const element = useRef<HTMLDialogElement>(null);
  const titelId = useId();
  useEffect(() => {
    const dialog = element.current;
    if (!dialog) return;
    if (offen && !dialog.open) dialog.showModal();
    if (!offen && dialog.open) dialog.close();
  }, [offen]);
  return (
    <dialog
      ref={element}
      className="dialog"
      aria-labelledby={titelId}
      onClose={schliessen}
      onCancel={(e) => {
        e.preventDefault();
        schliessen();
      }}
    >
      {offen && (
        <>
          <div className="dialog-kopf">
            <h2 id={titelId}>{titel}</h2>
            <Knopf art="leise" nurSymbol symbol={<X />} onClick={schliessen}>
              {t("dialog.schliessen")}
            </Knopf>
          </div>
          <div className="dialog-inhalt">{children}</div>
          {fuss && <div className="dialog-fuss">{fuss}</div>}
        </>
      )}
    </dialog>
  );
}

/* --- Tabelle mit sortierbaren Spalten und festem Kopf ------------------------------------ */

export interface Spalte<T> {
  id: string;
  titel: string;
  wert: (zeile: T) => string | number | null;
  anzeige?: (zeile: T) => ReactNode;
  zahl?: boolean;
  sortierbar?: boolean;
}

type Richtung = "ascending" | "descending";

export function Tabelle<T>({
  spalten,
  zeilen,
  schluessel,
  beschriftung,
  start,
  hoehe,
  gewaehlt,
  stapeln = false,
}: {
  spalten: Spalte<T>[];
  zeilen: T[];
  schluessel: (zeile: T) => string;
  beschriftung: string;
  start?: { spalte: string; richtung: Richtung };
  hoehe?: number;
  gewaehlt?: string;
  /* Auf schmalen Bildschirmen steht jede Zeile als Karte mit beschrifteten Werten. */
  stapeln?: boolean;
}) {
  const { t, sprache } = useSprache();
  const [sortierung, setzeSortierung] = useState(start ?? null);
  const sortiert = useMemo(() => {
    if (!sortierung) return zeilen;
    const spalte = spalten.find((s) => s.id === sortierung.spalte);
    if (!spalte) return zeilen;
    const vergleich = new Intl.Collator(sprache, { numeric: true });
    const faktor = sortierung.richtung === "ascending" ? 1 : -1;
    return [...zeilen].sort((a, b) => {
      const x = spalte.wert(a);
      const y = spalte.wert(b);
      if (x === null) return 1;
      if (y === null) return -1;
      if (typeof x === "number" && typeof y === "number") return (x - y) * faktor;
      return vergleich.compare(String(x), String(y)) * faktor;
    });
  }, [zeilen, spalten, sortierung, sprache]);
  const umschalten = (id: string) =>
    setzeSortierung((alt) =>
      alt?.spalte === id && alt.richtung === "ascending"
        ? { spalte: id, richtung: "descending" }
        : { spalte: id, richtung: "ascending" },
    );
  return (
    <div
      className="tabelle-rahmen"
      style={hoehe ? { maxHeight: hoehe } : undefined}
      tabIndex={hoehe ? 0 : undefined}
      role={hoehe ? "region" : undefined}
      aria-label={hoehe ? beschriftung : undefined}
    >
      <table className="tabelle" data-stapeln={stapeln || undefined}>
        <caption className="nur-vorleser">{beschriftung}</caption>
        <thead>
          <tr>
            {spalten.map((s) => {
              const richtung = sortierung?.spalte === s.id ? sortierung.richtung : undefined;
              return (
                <th key={s.id} scope="col" aria-sort={richtung} data-zahl={s.zahl || undefined}>
                  {s.sortierbar === false ? (
                    s.titel
                  ) : (
                    <button
                      type="button"
                      className="sortier-knopf"
                      onClick={() => umschalten(s.id)}
                      aria-label={t("tabelle.sortieren", { spalte: s.titel })}
                    >
                      {s.titel}
                      {richtung === "ascending" ? (
                        <ArrowUp aria-hidden="true" />
                      ) : richtung === "descending" ? (
                        <ArrowDown aria-hidden="true" />
                      ) : (
                        <ArrowDownUp aria-hidden="true" />
                      )}
                    </button>
                  )}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {sortiert.map((zeile) => {
            const id = schluessel(zeile);
            return (
              <tr key={id} aria-selected={gewaehlt === undefined ? undefined : gewaehlt === id}>
                {spalten.map((s) => (
                  <td key={s.id} data-spalte={s.id} data-zahl={s.zahl || undefined} data-titel={stapeln ? s.titel : undefined}>
                    {s.anzeige ? s.anzeige(zeile) : (s.wert(zeile) ?? "")}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
