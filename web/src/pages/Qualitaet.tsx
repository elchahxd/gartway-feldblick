import { Navigate, NavLink, useParams } from "react-router";
import { useSprache, type Schluessel } from "../i18n";
import { Laufbericht } from "../qualitaet/Bericht";
import { BeobachtungBereich } from "../qualitaet/Beobachtung";
import { FehlerBereich } from "../qualitaet/Fehleranalyse";
import { LaeufeBereich } from "../qualitaet/Laeufe";
import { DokumentAnsicht, PruefsatzAnsicht, PruefsaetzeBereich } from "../qualitaet/Pruefsaetze";
import { ReifegradAnsicht, ReifegradUebersicht } from "../qualitaet/Reifegrad";
import { Laufvergleich } from "../qualitaet/Vergleich";
import { useBrotkrumen } from "../shell/Pfad";

const BEREICHE = ["reifegrad", "laeufe", "pruefsaetze", "fehler", "beobachtung"] as const;
type Bereich = (typeof BEREICHE)[number];

const INHALT: Record<Bereich, () => React.JSX.Element> = {
  reifegrad: ReifegradUebersicht,
  laeufe: LaeufeBereich,
  pruefsaetze: PruefsaetzeBereich,
  fehler: FehlerBereich,
  beobachtung: BeobachtungBereich,
};

function istBereich(wert: string | undefined): wert is Bereich {
  return BEREICHE.includes(wert as Bereich);
}

export function Qualitaet() {
  const { bereich } = useParams();
  const { t } = useSprache();
  const gueltig = istBereich(bereich) ? bereich : null;
  useBrotkrumen(gueltig ? [{ text: t(`qualitaet.bereich_${gueltig}` as Schluessel) }] : []);
  if (!gueltig) return <Navigate to="/qualitaet/reifegrad" replace />;
  const Inhalt = INHALT[gueltig];
  return (
    <div className="seite qualitaet">
      <div className="seite-kopf">
        <div>
          <p className="seite-oberzeile">{t("navi.qualitaet")}</p>
          <h1>{t(`qualitaet.titel_${gueltig}` as Schluessel)}</h1>
          <p>{t(`qualitaet.text_${gueltig}` as Schluessel)}</p>
        </div>
      </div>
      <nav className="bereichsleiste" aria-label={t("qualitaet.bereiche")}>
        <ul>
          {BEREICHE.map((b) => (
            <li key={b}>
              <NavLink to={`/qualitaet/${b}`}>{t(`qualitaet.bereich_${b}` as Schluessel)}</NavLink>
            </li>
          ))}
        </ul>
      </nav>
      <Inhalt />
    </div>
  );
}

export function QualitaetLauf() {
  return (
    <div className="seite qualitaet">
      <Laufbericht />
    </div>
  );
}

export function QualitaetVergleich() {
  return (
    <div className="seite qualitaet">
      <Laufvergleich />
    </div>
  );
}

export function QualitaetPruefsatz() {
  return (
    <div className="seite qualitaet">
      <PruefsatzAnsicht />
    </div>
  );
}

export function QualitaetReifegrad() {
  return (
    <div className="seite qualitaet">
      <ReifegradAnsicht />
    </div>
  );
}

export function QualitaetDokument() {
  return (
    <div className="seite qualitaet">
      <DokumentAnsicht />
    </div>
  );
}
