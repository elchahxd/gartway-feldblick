import { CircleAlert, Cpu, Inbox } from "lucide-react";
import type { ReactNode } from "react";
import { ApiFehler } from "../api/client";
import { useSprache } from "../i18n";
import { bereitIn, useJetzt } from "./bereit";
import { Knopf } from "./Grundbausteine";

/* Platzhalter für Listen mit Vorschaubild, Name und Wert je Zeile, wie die Prüfliste. */
export function ZeilenSkelett({ zeilen = 6 }: { zeilen?: number }) {
  const { t } = useSprache();
  return (
    <div className="zeilen-skelett" role="status" aria-label={t("zustand.laden")}>
      {Array.from({ length: zeilen }, (_, i) => (
        <div className="zeilen-skelett-zeile" key={i}>
          <div className="skelett zeilen-skelett-bild" />
          <div className="zeilen-skelett-text">
            <div className="skelett" style={{ width: `${55 - (i % 3) * 10}%`, height: 16 }} />
            <div className="skelett" style={{ width: `${35 + (i % 2) * 10}%`, height: 12 }} />
          </div>
          <div className="skelett" style={{ width: 56, height: 16 }} />
        </div>
      ))}
    </div>
  );
}

/* Platzhalter für eine Kennzahl, so hoch wie ihr Wert. */
export function KennzahlSkelett() {
  return <span className="skelett kennzahl-skelett" aria-hidden="true" />;
}

/* Platzhalter in der Form des späteren Inhalts, damit beim Laden nichts springt. */
export function Skelett({
  breite = "100%",
  hoehe = 16,
  zeilen = 1,
}: {
  breite?: string | number;
  hoehe?: number;
  zeilen?: number;
}) {
  const { t } = useSprache();
  return (
    <div className="skelett-gruppe" role="status" aria-label={t("zustand.laden")}>
      {Array.from({ length: zeilen }, (_, i) => (
        <div
          key={i}
          className="skelett"
          style={{ width: i === zeilen - 1 && zeilen > 1 ? "60%" : breite, height: hoehe }}
        />
      ))}
    </div>
  );
}

export function LeerZustand({
  titel,
  text,
  aktion,
  symbol,
}: {
  titel: string;
  text?: ReactNode;
  aktion?: ReactNode;
  symbol?: ReactNode;
}) {
  return (
    <div className="zustand" data-art="leer">
      {symbol ?? <Inbox aria-hidden="true" />}
      <div className="zustand-titel">{titel}</div>
      {text && <p className="zustand-text">{text}</p>}
      {aktion}
    </div>
  );
}

export function fehlerText(fehler: unknown, sprache: "de" | "en", rueckfall: string): string {
  if (fehler instanceof ApiFehler) {
    if (fehler.code === "netz") return "";
    if (fehler.meldung) return fehler.meldung[sprache];
  }
  return rueckfall;
}

export function FehlerZustand({
  fehler,
  erneut,
  titel,
}: {
  fehler: unknown;
  erneut?: () => void;
  titel?: string;
}) {
  const { t, sprache } = useSprache();
  const netz = fehler instanceof ApiFehler && fehler.code === "netz";
  // Ein Proxy vor dem Server antwortet bei Wartung oder Überlast mit 502 bis 504 ohne eigene Meldung.
  const voruebergehend = fehler instanceof ApiFehler && fehler.status >= 502 && fehler.status <= 504;
  const rueckfall = voruebergehend ? t("fehler.voruebergehend") : t("fehler.unbekannt");
  const text = netz ? t("fehler.netz") : fehlerText(fehler, sprache, rueckfall);
  return (
    <div className="zustand" data-art="fehler" role="alert">
      <CircleAlert aria-hidden="true" />
      <div className="zustand-titel">{titel ?? t("zustand.fehler")}</div>
      <p className="zustand-text">{text}</p>
      {/* Antwortcode und Kennung der Anfrage helfen dem Betrieb, den Fehler im Protokoll zu finden. */}
      {fehler instanceof ApiFehler && fehler.status >= 400 && (
        <p className="zustand-technik">
          {fehler.anfrage
            ? t("zustand.technik", { status: String(fehler.status), anfrage: fehler.anfrage.slice(0, 8) })
            : t("zustand.technikOhne", { status: String(fehler.status) })}
        </p>
      )}
      {erneut && (
        <Knopf art="zweit" onClick={erneut}>
          {t("zustand.erneut")}
        </Knopf>
      )}
    </div>
  );
}

/* Wartet auf die GPU, mit Position in der Warteschlange und erwarteter Startzeit. */
export function GpuWartezustand({
  position,
  bereitGegen,
}: {
  position?: number;
  bereitGegen?: string | null;
}) {
  const { t, zeit, zahl } = useSprache();
  const jetzt = useJetzt(Boolean(bereitGegen), 5000);
  const dauer = bereitGegen ? bereitIn(bereitGegen, jetzt, t, zahl) : null;
  return (
    <div className="zustand" data-art="gpu" role="status">
      <Cpu aria-hidden="true" />
      <div className="zustand-titel">{t("zustand.gpuWarten")}</div>
      <p className="zustand-text">
        {bereitGegen ? (dauer ? t("zustand.gpuStartIn", { dauer }) : t("zustand.gpuStart", { zeit: zeit(bereitGegen) })) : null}
        {bereitGegen && position ? " " : null}
        {position ? t("zustand.gpuPosition", { position }) : null}
      </p>
      <div className="zustand-fortschritt" aria-hidden="true">
        <span />
      </div>
    </div>
  );
}
