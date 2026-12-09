import type { ReactNode } from "react";
import { useSprache } from "../i18n";

/*
 * Kartenrahmen: Fläche für MapLibre, Quellenangabe immer sichtbar, Werkzeuge oben rechts.
 * Jede Karte hat zusätzlich eine gleichwertige Listenansicht außerhalb des Rahmens.
 */
export function Kartenrahmen({
  beschriftung,
  quelle,
  hoehe = 360,
  werkzeuge,
  children,
  grundkarteAus,
  grundkarteFehlt,
}: {
  beschriftung: string;
  quelle: ReactNode;
  hoehe?: number | string;
  werkzeuge?: ReactNode;
  children?: ReactNode;
  grundkarteAus?: boolean;
  /** Die Grundkarte ist freigegeben, ließ sich im Browser aber nicht laden. */
  grundkarteFehlt?: boolean;
}) {
  const { t } = useSprache();
  return (
    <section className="kartenrahmen" style={{ height: hoehe }} aria-label={beschriftung}>
      <div className="kartenrahmen-flaeche">{children}</div>
      {werkzeuge && <div className="kartenrahmen-werkzeuge">{werkzeuge}</div>}
      <div className="kartenrahmen-quelle">
        {grundkarteFehlt
          ? `${t("karte.grundkarteNichtErreichbar")} · `
          : grundkarteAus
            ? `${t("karte.ohneGrundkarte")} · `
            : ""}
        {t("karte.quelle")}: {quelle}
      </div>
    </section>
  );
}

/* Bildbetrachter auf dem Lichttisch: dunkle, neutrale Fläche, damit Farben im Foto stimmen. */
export function Betrachterrahmen({
  beschriftung,
  hoehe = 480,
  leiste,
  hinweis,
  children,
}: {
  beschriftung: string;
  hoehe?: number | string;
  leiste?: ReactNode;
  hinweis?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <section className="betrachter" style={{ height: hoehe }} aria-label={beschriftung}>
      <div className="betrachter-buehne">{children}</div>
      {(leiste || hinweis) && (
        <div className="betrachter-leiste">
          {leiste}
          {hinweis && <span className="betrachter-hinweis">{hinweis}</span>}
        </div>
      )}
    </section>
  );
}
