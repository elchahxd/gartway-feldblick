import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Printer } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router";
import { api } from "../api/client";
import { useSitzung } from "../api/sitzung";
import { ArtenTafel } from "../auswertung/Arten";
import { BeschreibungTafel } from "../auswertung/Beschreibung";
import { DichteTafel } from "../auswertung/Dichte";
import { ExportTafel } from "../auswertung/Export";
import { stellenFuer, zaehlgruppen, type Artenliste, type Dichteschaetzung, type Markierungsklasse, type Zusammensetzung } from "../auswertung/typen";
import { ZusammensetzungTafel } from "../auswertung/Zusammensetzung";
import { Abzeichen } from "../components/Grundbausteine";
import { FehlerZustand, LeerZustand, Skelett } from "../components/Zustaende";
import { text } from "../foto/Ergebnisse";
import { useSprache, type Schluessel } from "../i18n";
import { useBrotkrumen } from "../shell/Pfad";
import { statusArt, type Erhebung } from "./Projekt";
import type { Projekt } from "./Projekte";

/* Lädt einen Abschnitt mit reserviertem Raum, Fehler mit „Erneut versuchen“. */
function Abschnitt<T>({
  abfrage,
  id,
  titel,
  hoehe = 320,
  children,
}: {
  abfrage: { isPending: boolean; isError: boolean; error: unknown; data: T | undefined; refetch: () => unknown };
  id: string;
  titel: string;
  hoehe?: number;
  children: (daten: T) => ReactNode;
}) {
  if (abfrage.isPending) {
    return (
      <section id={id} className="tafel auswertung-abschnitt" aria-busy="true" aria-label={titel}>
        <div className="abschnitt-reserve" style={{ minHeight: hoehe }}>
          <Skelett zeilen={5} hoehe={20} />
        </div>
      </section>
    );
  }
  if (abfrage.isError || abfrage.data === undefined) {
    return (
      <section id={id} className="tafel auswertung-abschnitt" aria-label={titel}>
        <FehlerZustand fehler={abfrage.error} erneut={() => void abfrage.refetch()} />
      </section>
    );
  }
  return <>{children(abfrage.data)}</>;
}

export function Auswertung() {
  const { erhebungId = "" } = useParams();
  const { t, sprache, zahl, datum } = useSprache();
  const { hatRolle } = useSitzung();
  const leitung = hatRolle("MANAGER");
  const [gruppe, setzeGruppe] = useState("blueten/bluete");

  const erhebung = useQuery({
    queryKey: ["erhebung", erhebungId],
    queryFn: () => api<Erhebung>(`/api/v1/surveys/${erhebungId}`),
  });
  const projektId = erhebung.data?.project_id ?? "";
  const projekt = useQuery({
    queryKey: ["projekt", projektId],
    queryFn: () => api<Projekt>(`/api/v1/projects/${projektId}`),
    enabled: Boolean(projektId),
  });
  const arten = useQuery({
    queryKey: ["erhebung", erhebungId, "arten"],
    queryFn: () => api<Artenliste>(`/api/v1/surveys/${erhebungId}/species`),
  });
  const klassen = useQuery({
    queryKey: ["markierungsklassen"],
    queryFn: () => api<Markierungsklasse[]>("/api/v1/marking-classes"),
    staleTime: 10 * 60_000,
  });
  const [objektmenge, gruppenname] = gruppe.split("/");
  const dichte = useQuery({
    queryKey: ["erhebung", erhebungId, "dichte", gruppe],
    queryFn: () => api<Dichteschaetzung>(`/api/v1/surveys/${erhebungId}/density?object_set=${objektmenge ?? ""}&group=${gruppenname ?? ""}`),
  });
  const zusammensetzung = useQuery({
    queryKey: ["erhebung", erhebungId, "zusammensetzung"],
    queryFn: () => api<Zusammensetzung>(`/api/v1/surveys/${erhebungId}/composition`),
  });
  const flaechen = useQuery({
    queryKey: ["erhebung", erhebungId, "flaechen"],
    queryFn: () => api<GeoJSON.FeatureCollection>(`/api/v1/surveys/${erhebungId}/plots`),
  });

  useBrotkrumen([
    ...(projekt.data ? [{ text: projekt.data.name, ziel: `/projekte/${projektId}` }] : []),
    ...(erhebung.data ? [{ text: erhebung.data.name, ziel: `/erhebungen/${erhebungId}` }] : []),
    { text: t("auswertung.titel") },
  ]);

  const gruppen = useMemo(
    () => zaehlgruppen(klassen.data ?? []).map((g) => ({ wert: `${g.object_set}/${g.group}`, text: text(g.text, sprache) })),
    [klassen.data, sprache],
  );

  if (erhebung.isPending) {
    return (
      <div className="seite" aria-busy="true">
        <Skelett zeilen={4} hoehe={24} />
      </div>
    );
  }
  if (erhebung.isError || !erhebung.data) {
    return (
      <div className="seite">
        <FehlerZustand fehler={erhebung.error} erneut={() => void erhebung.refetch()} />
      </div>
    );
  }
  const e = erhebung.data;
  const d = dichte.data?.density;
  const dichteName = dichte.data ? text(dichte.data.label, sprache) : "";

  return (
    <div className="seite auswertung">
      <div className="seite-kopf">
        <div>
          <p className="seite-oberzeile">{e.name}</p>
          <h1>{t("auswertung.titel")}</h1>
          <p className="seite-unterzeile reihe-eng">
            <Abzeichen art={statusArt(e.status)}>{t(`erhebungsstatus.${e.status}` as Schluessel)}</Abzeichen>
            <span className="aufzaehlung">
              <span>{t(`methode.${e.method}` as Schluessel)}</span>
              <span>{t(`plan.${e.sampling_design}` as Schluessel)}</span>
              {e.start_date && <span>{e.end_date ? t("allgemein.zeitraum", { von: datum(e.start_date), bis: datum(e.end_date) }) : t("allgemein.ab", { von: datum(e.start_date) })}</span>}
            </span>
          </p>
        </div>
        <div className="reihe-eng">
          <Link className="knopf" data-art="leise" to={`/erhebungen/${erhebungId}`}>
            <ArrowLeft aria-hidden="true" />
            {t("auswertung.zurErhebung")}
          </Link>
          <Link className="knopf" data-art="zweit" to={`/erhebungen/${erhebungId}/bericht`}>
            <Printer aria-hidden="true" />
            {t("auswertung.druckansicht")}
          </Link>
        </div>
      </div>

      <dl className="kennzahlen" aria-label={t("auswertung.kennzahlen")}>
        <div>
          <dt>{t("erhebung.fotos")}</dt>
          <dd>{zahl(e.photos)}</dd>
        </div>
        <div>
          <dt>{t("erhebung.probeflaechen")}</dt>
          <dd>{zahl(e.plots)}</dd>
        </div>
        <div>
          <dt>{t("auswertung.bestaetigteTaxa")}</dt>
          <dd>{arten.data ? zahl(arten.data.confirmed.length) : "…"}</dd>
        </div>
        <div>
          <dt>{t("auswertung.vorgeschlageneTaxa")}</dt>
          <dd>{arten.data ? zahl(arten.data.proposed.length) : "…"}</dd>
        </div>
        <div>
          <dt>{t("auswertung.mittlereDichte", { objekt: dichteName })}</dt>
          <dd>
            {d ? (
              <>
                {zahl(d.mean, stellenFuer(d.mean))}
                <span className="kennzahl-zusatz">
                  {t("auswertung.kennzahlIntervall", { unten: zahl(d.lower, stellenFuer(d.lower)), oben: zahl(d.upper, stellenFuer(d.upper)) })}
                </span>
              </>
            ) : dichte.isPending ? (
              "…"
            ) : (
              t("allgemein.keine")
            )}
          </dd>
        </div>
      </dl>

      <nav className="sprungleiste" aria-label={t("auswertung.abschnitte")}>
        <a href="#beschreibung">{t("auswertung.beschreibung")}</a>
        <a href="#arten">{t("auswertung.arten")}</a>
        <a href="#dichte">{t("auswertung.dichte")}</a>
        <a href="#zusammensetzung">{t("auswertung.zusammensetzung")}</a>
        {leitung && <a href="#export">{t("auswertung.export")}</a>}
      </nav>

      {e.photos === 0 ? (
        <LeerZustand titel={t("auswertung.leer")} text={t("auswertung.leerText")} aktion={<Link to={`/erhebungen/${erhebungId}`}>{t("auswertung.zurErhebung")}</Link>} />
      ) : (
        <>
          <BeschreibungTafel erhebungId={erhebungId} darfVerwalten={leitung} />
          <Abschnitt abfrage={arten} id="arten" titel={t("auswertung.arten")}>
            {(daten) => <ArtenTafel arten={daten} />}
          </Abschnitt>
          <Abschnitt abfrage={dichte} id="dichte" titel={t("auswertung.dichte")}>
            {(daten) => <DichteTafel dichte={daten} gruppen={gruppen} gruppe={gruppe} setzeGruppe={setzeGruppe} />}
          </Abschnitt>
          <Abschnitt abfrage={zusammensetzung} id="zusammensetzung" titel={t("auswertung.zusammensetzung")} hoehe={480}>
            {(daten) => <ZusammensetzungTafel zusammensetzung={daten} flaechen={flaechen.data} gebiet={e.area} dichte={dichte.data} />}
          </Abschnitt>
          {leitung && <ExportTafel erhebungId={erhebungId} projektId={projektId} />}
        </>
      )}
    </div>
  );
}
