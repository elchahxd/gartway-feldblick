import { useSprache } from "../i18n";

/*
 * Bestimmungszettel nach dem Vorbild der Etiketten im Herbarium. Jede Bestimmung erhält einen
 * Zettel mit Marke (det. für eine Bestimmung, conf. für eine Bestätigung, rev. für eine
 * Änderung), Namen und Herkunft. Automatische Bestimmungen haben einen gestrichelten Rand,
 * Zettel von Fachleuten einen durchgezogenen. Der jüngste Zettel liegt oben.
 */

export type ZettelMarke = "det" | "conf" | "rev";

export interface Zettel {
  id: string;
  marke: ZettelMarke;
  wissenschaftlich: string;
  deutsch?: string | null;
  rang?: string | null;
  automatisch: boolean;
  wer: string;
  wann: string;
  zusatz?: string | null;
}

export function Bestimmungszettel({ zettel }: { zettel: Zettel }) {
  const { t, datum } = useSprache();
  const marke = t(`zettel.${zettel.marke}`);
  return (
    <div className="zettel" data-automatisch={zettel.automatisch || undefined}>
      <span className="zettel-marke" aria-hidden="true">
        {marke}
      </span>
      <span className="zettel-name">
        <span className="nur-vorleser">{marke} </span>
        <span className="art">{zettel.wissenschaftlich}</span>
        {zettel.rang && <span> ({zettel.rang})</span>}
        {zettel.deutsch && <span className="kandidat-deutsch">{zettel.deutsch}</span>}
      </span>
      <span className="zettel-herkunft">
        {zettel.wer}, {datum(zettel.wann)}
        {zettel.zusatz ? `, ${zettel.zusatz}` : ""} ·{" "}
        {zettel.automatisch ? t("zettel.automatisch") : t("zettel.geprueft")}
      </span>
    </div>
  );
}

export function Zettelstapel({ zettel, beschriftung }: { zettel: Zettel[]; beschriftung: string }) {
  return (
    <div className="zettel-stapel" role="list" aria-label={beschriftung}>
      {zettel.map((z) => (
        <div role="listitem" key={z.id}>
          <Bestimmungszettel zettel={z} />
        </div>
      ))}
    </div>
  );
}
