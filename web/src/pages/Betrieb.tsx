import { Navigate, NavLink, useParams } from "react-router";
import { DiensteBereich } from "../betrieb/Dienste";
import { EinstellungenBereich } from "../betrieb/Einstellungen";
import { GpuBereich } from "../betrieb/Gpu";
import { KontenBereich } from "../betrieb/Konten";
import { ModelleBereich } from "../betrieb/Modelle";
import { ProtokollBereich } from "../betrieb/Protokoll";
import { SystemBereich } from "../betrieb/System";
import { WarteschlangeBereich } from "../betrieb/Warteschlange";
import { useSprache, type Schluessel } from "../i18n";
import { useBrotkrumen } from "../shell/Pfad";

const BEREICHE = ["gpu", "warteschlange", "modelle", "dienste", "system", "einstellungen", "konten", "protokoll"] as const;
type Bereich = (typeof BEREICHE)[number];

const INHALT: Record<Bereich, () => React.JSX.Element> = {
  gpu: GpuBereich,
  warteschlange: WarteschlangeBereich,
  modelle: ModelleBereich,
  dienste: DiensteBereich,
  system: SystemBereich,
  einstellungen: EinstellungenBereich,
  konten: KontenBereich,
  protokoll: ProtokollBereich,
};

function istBereich(wert: string | undefined): wert is Bereich {
  return BEREICHE.includes(wert as Bereich);
}

export function Betrieb() {
  const { bereich } = useParams();
  const { t } = useSprache();
  const gueltig = istBereich(bereich) ? bereich : null;
  useBrotkrumen(gueltig ? [{ text: t(`betrieb.bereich_${gueltig}` as Schluessel) }] : []);
  if (!gueltig) return <Navigate to="/betrieb/gpu" replace />;
  const Inhalt = INHALT[gueltig];
  return (
    <div className="seite betrieb">
      <div className="seite-kopf">
        <div>
          <p className="seite-oberzeile">{t("navi.betrieb")}</p>
          <h1>{t(`betrieb.bereich_${gueltig}` as Schluessel)}</h1>
          <p>{t(`betrieb.text_${gueltig}` as Schluessel)}</p>
        </div>
      </div>
      <nav className="bereichsleiste" aria-label={t("betrieb.bereiche")}>
        <ul>
          {BEREICHE.map((b) => (
            <li key={b}>
              <NavLink to={`/betrieb/${b}`}>{t(`betrieb.bereich_${b}` as Schluessel)}</NavLink>
            </li>
          ))}
        </ul>
      </nav>
      <Inhalt />
    </div>
  );
}
