import { Link } from "react-router";
import { Abzeichen } from "../components/Grundbausteine";
import { Tabelle, type Spalte } from "../components/Struktur";
import { LeerZustand } from "../components/Zustaende";
import { text } from "../foto/Ergebnisse";
import { useSprache } from "../i18n";
import type { Artenliste, Artzeile } from "./typen";
import { volksname } from "../i18n/artnamen";

function Taxon({ zeile }: { zeile: Artzeile }) {
  const { sprache } = useSprache();
  const name = volksname(zeile, sprache);
  return (
    <span className="taxon-zelle">
      <span className="art">{zeile.canonical_name}</span>
      {name && <span className="kandidat-deutsch">{name}</span>}
    </span>
  );
}

/* Ältester Abruf je Dienst über alle Taxa, damit der Stand der Quellen ehrlich bleibt. */
function quellenStand(zeilen: Artzeile[]): Record<string, string> {
  const stand: Record<string, string> = {};
  for (const z of zeilen) {
    for (const [dienst, q] of Object.entries(z.sources)) {
      if (!q.retrieved_at) continue;
      const alt = stand[dienst];
      if (!alt || q.retrieved_at < alt) stand[dienst] = q.retrieved_at;
    }
  }
  return stand;
}

export function ArtenTafel({ arten }: { arten: Artenliste }) {
  const { t, sprache, zahl, prozent, datum } = useSprache();
  const gemeinsam: Spalte<Artzeile>[] = [
    { id: "taxon", titel: t("arten.taxon"), wert: (z) => z.canonical_name, anzeige: (z) => <Taxon zeile={z} /> },
    { id: "familie", titel: t("arten.familie"), wert: (z) => z.family ?? "" },
    { id: "fotos", titel: t("arten.fotos"), wert: (z) => z.photos, anzeige: (z) => zahl(z.photos), zahl: true },
    { id: "flaechen", titel: t("arten.probeflaechen"), wert: (z) => z.plots, anzeige: (z) => zahl(z.plots), zahl: true },
  ];
  const kontext: Spalte<Artzeile>[] = [
    {
      id: "funde",
      titel: t("arten.fundmeldungen"),
      wert: (z) => z.occurrences?.count ?? null,
      anzeige: (z) =>
        z.occurrences
          ? t("arten.fundmeldungenText", { anzahl: zahl(z.occurrences.count), km: zahl(z.occurrences.radius_km) })
          : t("arten.keineAngabe"),
      zahl: true,
    },
    {
      id: "gefaehrdung",
      titel: t("arten.gefaehrdung"),
      wert: (z) => z.threat?.code ?? null,
      anzeige: (z) => (z.threat ? t("arten.gefaehrdungText", { code: z.threat.code }) : t("arten.keineAngabe")),
    },
    {
      id: "interaktionen",
      titel: t("arten.interaktionen"),
      wert: (z) => z.interactions.reduce((s, i) => s + i.partners, 0) || null,
      anzeige: (z) =>
        z.interactions.length ? (
          <ul className="zellenliste">
            {z.interactions.map((i) => (
              <li key={i.kind}>{t("arten.interaktionText", { anzahl: zahl(i.partners), art: text(i.label, sprache) })}</li>
            ))}
          </ul>
        ) : (
          t("arten.keineAngabe")
        ),
    },
    {
      id: "foto",
      titel: t("arten.foto"),
      wert: () => null,
      sortierbar: false,
      anzeige: (z) =>
        z.photo_ids[0] ? (
          <Link to={`/fotos/${z.photo_ids[0]}`}>
            {t("arten.fotoAnsehen")}
            <span className="nur-vorleser"> {t("arten.fotoMit", { art: z.canonical_name })}</span>
          </Link>
        ) : null,
    },
  ];
  const vorgeschlagen: Spalte<Artzeile>[] = [
    ...gemeinsam,
    {
      id: "wahrscheinlichkeit",
      titel: t("arten.hoechste"),
      wert: (z) => z.best_probability,
      anzeige: (z) => (z.best_probability !== null ? prozent(z.best_probability) : ""),
      zahl: true,
    },
    ...kontext,
  ];
  const stand = quellenStand([...arten.confirmed, ...arten.proposed]);
  return (
    <section id="arten" className="tafel auswertung-abschnitt" aria-labelledby="titel-arten">
      <div className="abschnitt-kopf">
        <h2 id="titel-arten">{t("auswertung.arten")}</h2>
        <p className="abschnitt-text">
          {t("arten.ueberblick", {
            bestaetigt: zahl(arten.confirmed.length),
            vorgeschlagen: zahl(arten.proposed.length),
            fotos: zahl(arten.identified_photos),
            gesamt: zahl(arten.photos),
          })}
        </p>
      </div>
      <div className="artengruppe">
        <h3 className="reihe-eng">
          {t("arten.bestaetigt")}
          <Abzeichen art="erfolg">{zahl(arten.confirmed.length)}</Abzeichen>
        </h3>
        {arten.confirmed.length ? (
          <Tabelle
            spalten={[...gemeinsam, ...kontext]}
            zeilen={arten.confirmed}
            schluessel={(z) => String(z.taxon_id)}
            beschriftung={t("arten.bestaetigt")}
            start={{ spalte: "fotos", richtung: "descending" }}
            hoehe={arten.confirmed.length > 12 ? 520 : undefined}
          />
        ) : (
          <LeerZustand titel={t("arten.keineBestaetigt")} text={t("arten.keineBestaetigtText")} />
        )}
      </div>
      <div className="artengruppe">
        <h3 className="reihe-eng">
          {t("arten.vorgeschlagen")}
          <Abzeichen art="automatisch">{zahl(arten.proposed.length)}</Abzeichen>
        </h3>
        <p className="abschnitt-text">{t("arten.vorgeschlagenText")}</p>
        {arten.proposed.length ? (
          <Tabelle
            spalten={vorgeschlagen}
            zeilen={arten.proposed}
            schluessel={(z) => String(z.taxon_id)}
            beschriftung={t("arten.vorgeschlagen")}
            start={{ spalte: "fotos", richtung: "descending" }}
            hoehe={arten.proposed.length > 12 ? 520 : undefined}
          />
        ) : (
          <p className="leiste-hinweis">{t("arten.keineVorgeschlagen")}</p>
        )}
      </div>
      <p className="quelle">
        {t("arten.kontextQuelle")}{" "}
        {Object.keys(stand).length
          ? Object.entries(stand)
              .map(([dienst, zeit]) => t("arten.stand", { dienst: dienst.toUpperCase() === "GLOBI" ? "GloBI" : dienst.toUpperCase(), datum: datum(zeit) }))
              .join(", ")
          : t("arten.ohneStand")}
      </p>
    </section>
  );
}
