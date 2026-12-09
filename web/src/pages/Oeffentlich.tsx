import { useQuery } from "@tanstack/react-query";
import { EyeOff, Hourglass, Lock, ShieldCheck } from "lucide-react";
import { useMemo, type ReactNode } from "react";
import { useParams } from "react-router";
import { api, ApiFehler } from "../api/client";
import { bandText, useInstanz } from "../api/sitzung";
import { Artpaar } from "../components/Artname";
import { Abzeichen, Meldung } from "../components/Grundbausteine";
import { FehlerZustand, LeerZustand, Skelett } from "../components/Zustaende";
import { useSprache, type Schluessel } from "../i18n";
import { volksname } from "../i18n/artnamen";
import { umfangVon } from "../karte/Gebiet";
import { farbwert, Karte, type MerkmalEbene } from "../karte/Karte";
import { Signet, Sprachwahl } from "../shell/Rahmen";

/* Antwort der öffentlichen Leseansicht. Namen folgen der Schnittstelle. */
interface OeffentlicherOrt {
  lon: number;
  lat: number;
  uncertainty_m: number | null;
  generalized: boolean;
}

interface OeffentlichesFoto {
  id: string;
  number: number;
  captured_on: string | null;
  license: string;
  creator: string | null;
  place: OeffentlicherOrt | null;
  image: "bereit" | "wartet" | "fehlgeschlagen" | "intern";
}

interface OeffentlichesTaxon {
  canonical_name: string;
  name_de: string | null;
  name_en: string | null;
  family: string | null;
  photos: number;
  confirmed: boolean;
  sensitive: boolean;
}

interface OeffentlicheErhebung {
  name: string;
  description: string;
  method: string;
  start_date: string | null;
  end_date: string | null;
  license: string;
  photos: OeffentlichesFoto[];
  taxa: OeffentlichesTaxon[];
  generalized: boolean;
  grid_degrees: number | null;
  area: GeoJSON.Geometry | null;
}

const OHNE_BILD: Record<Exclude<OeffentlichesFoto["image"], "bereit">, { text: Schluessel; symbol: ReactNode }> = {
  wartet: { text: "oeffentlich.wartet", symbol: <Hourglass aria-hidden="true" /> },
  fehlgeschlagen: { text: "oeffentlich.fehlgeschlagen", symbol: <EyeOff aria-hidden="true" /> },
  intern: { text: "oeffentlich.intern", symbol: <Lock aria-hidden="true" /> },
};

/* Rasterzellen um die verallgemeinerten Orte. Sie zeigen, wie grob die Angabe ist. */
/* Stellen nach dem Komma, mit denen eine Rastergröße wie 0,05 Grad ungekürzt erscheint. */
function nachkommastellen(wert: number): number {
  return Math.min(4, String(wert).split(".")[1]?.length ?? 0);
}

function zellen(fotos: OeffentlichesFoto[], grad: number): GeoJSON.FeatureCollection {
  const mitten = new Map<string, [number, number]>();
  for (const f of fotos) if (f.place) mitten.set(`${f.place.lon},${f.place.lat}`, [f.place.lon, f.place.lat]);
  const h = grad / 2;
  return {
    type: "FeatureCollection",
    features: [...mitten.values()].map(([lon, lat]) => ({
      type: "Feature",
      properties: {},
      geometry: {
        type: "Polygon",
        coordinates: [
          [
            [lon - h, lat - h],
            [lon + h, lat - h],
            [lon + h, lat + h],
            [lon - h, lat + h],
            [lon - h, lat - h],
          ],
        ],
      },
    })),
  };
}

function Fotokarte({ daten }: { daten: OeffentlicheErhebung }) {
  const { t } = useSprache();
  const { ebenen, umfang } = useMemo(() => {
    const punkte: GeoJSON.FeatureCollection = {
      type: "FeatureCollection",
      features: daten.photos
        .filter((f) => f.place)
        .map((f) => ({
          type: "Feature",
          properties: { nummer: String(f.number) },
          geometry: { type: "Point", coordinates: [f.place?.lon ?? 0, f.place?.lat ?? 0] },
        })),
    };
    const akzent = farbwert("akzent", "#2a4d80");
    const liste: MerkmalEbene[] = [];
    if (daten.generalized && daten.grid_degrees) {
      liste.push({ id: "zellen", art: "flaechen", daten: zellen(daten.photos, daten.grid_degrees), farbe: akzent, deckkraft: 0.14 });
    } else {
      if (daten.area) {
        liste.push({
          id: "gebiet",
          art: "flaechen",
          daten: { type: "Feature", properties: {}, geometry: daten.area },
          farbe: akzent,
          deckkraft: 0.04,
          gestrichelt: true,
        });
      }
      liste.push({ id: "fotos", art: "punkte", daten: punkte, farbe: akzent, radius: 6, randbreite: 2 });
    }
    const geometrien = liste.flatMap((e) => ("features" in e.daten ? e.daten.features : [e.daten]).map((m) => m.geometry));
    return { ebenen: liste, umfang: umfangVon({ type: "GeometryCollection", geometries: geometrien }) };
  }, [daten]);
  if (!umfang) return null;
  return <Karte beschriftung={t("oeffentlich.karte")} ebenen={ebenen} umfang={umfang} hoehe={360} gedaempft />;
}

function Fotokachel({ foto, zugang }: { foto: OeffentlichesFoto; zugang: string }) {
  const { t, datum } = useSprache();
  const titel = t("oeffentlich.foto", { nummer: foto.number });
  const ohne = foto.image === "bereit" ? null : OHNE_BILD[foto.image];
  const adresse = `/api/v1/public/${encodeURIComponent(zugang)}/photos/${foto.id}/image`;
  return (
    <figure className="oeffentlich-foto">
      {ohne ? (
        <div className="oeffentlich-foto-leer" data-art={foto.image}>
          {ohne.symbol}
          <span>{t(ohne.text)}</span>
        </div>
      ) : (
        <a href={adresse} target="_blank" rel="noreferrer">
          <img src={adresse} alt={titel} loading="lazy" />
        </a>
      )}
      <figcaption>
        <span className="oeffentlich-foto-titel">{titel}</span>
        <span>
          {[
            foto.captured_on ? datum(foto.captured_on) : null,
            t(`lizenz.${foto.license}` as Schluessel),
            foto.creator ? t("oeffentlich.urheber", { urheber: foto.creator }) : null,
          ]
            .filter(Boolean)
            .join(", ")}
        </span>
      </figcaption>
    </figure>
  );
}

export function Oeffentlich() {
  const { zugang = "" } = useParams();
  const { t, sprache, zahl, datum } = useSprache();
  const instanz = useInstanz();
  const ansicht = useQuery({
    queryKey: ["oeffentlich", zugang],
    queryFn: () => api<OeffentlicheErhebung>(`/api/v1/public/${encodeURIComponent(zugang)}`),
    // Solange Fotos noch geprüft werden, fragt die Seite nach.
    refetchInterval: (q) => (q.state.data?.photos.some((f) => f.image === "wartet") ? 10_000 : false),
  });
  const name = instanz.data?.instance_name ?? "Feldblick";
  const band = bandText(instanz.data, sprache);

  let inhalt;
  if (ansicht.isPending) {
    inhalt = <Skelett zeilen={8} hoehe={24} />;
  } else if (ansicht.isError) {
    inhalt =
      ansicht.error instanceof ApiFehler && ansicht.error.status === 404 ? (
        <LeerZustand symbol={<Lock aria-hidden="true" />} titel={t("oeffentlich.nichtGefunden")} text={t("oeffentlich.nichtGefundenText")} />
      ) : (
        <FehlerZustand fehler={ansicht.error} erneut={() => void ansicht.refetch()} />
      );
  } else {
    const d = ansicht.data;
    const zeitraum =
      d.start_date && d.end_date
        ? t("allgemein.zeitraum", { von: datum(d.start_date), bis: datum(d.end_date) })
        : d.start_date
          ? datum(d.start_date)
          : null;
    const angaben = [
      t(`methode.${d.method}` as Schluessel),
      zeitraum,
      t(d.photos.length === 1 ? "oeffentlich.fotosEins" : "oeffentlich.fotosZahl", { anzahl: zahl(d.photos.length) }),
      t("oeffentlich.lizenz", { lizenz: t(`lizenz.${d.license}` as Schluessel) }),
    ].filter(Boolean);
    inhalt = (
      <>
        <header className="oeffentlich-titel">
          <p className="seite-oberzeile">{t("oeffentlich.ober")}</p>
          <h1>{d.name}</h1>
          <p className="oeffentlich-angaben">{angaben.join(", ")}</p>
          {d.description && <p className="oeffentlich-beschreibung">{d.description}</p>}
        </header>
        {d.generalized && d.grid_degrees !== null && (
          <Meldung art="hinweis" titel={t("oeffentlich.verallgemeinert")}>
            {t("oeffentlich.verallgemeinertText", { grad: zahl(d.grid_degrees, nachkommastellen(d.grid_degrees)) })}
          </Meldung>
        )}
        <section className="oeffentlich-abschnitt" aria-labelledby="oeffentlich-karte">
          <h2 id="oeffentlich-karte">{t(d.generalized ? "oeffentlich.zellen" : "oeffentlich.karte")}</h2>
          <Fotokarte daten={d} />
        </section>
        <section className="oeffentlich-abschnitt" aria-labelledby="oeffentlich-arten">
          <h2 id="oeffentlich-arten">{t("oeffentlich.arten")}</h2>
          {d.taxa.length === 0 ? (
            <p className="oeffentlich-hinweis">{t("oeffentlich.keineArten")}</p>
          ) : (
            <div className="tabelle-rahmen">
              <table className="tabelle oeffentlich-arten" data-stapeln="">
                <thead>
                  <tr>
                    <th scope="col">{t("arten.taxon")}</th>
                    <th scope="col">{t("arten.familie")}</th>
                    <th scope="col" data-zahl="">
                      {t("arten.fotos")}
                    </th>
                    <th scope="col">{t("oeffentlich.stand")}</th>
                  </tr>
                </thead>
                <tbody>
                  {d.taxa.map((a) => (
                    <tr key={a.canonical_name}>
                      <td data-titel={t("arten.taxon")}>
                        <Artpaar wissenschaftlich={a.canonical_name} volksname={volksname(a, sprache)} />
                      </td>
                      <td data-titel={t("arten.familie")}>{a.family ?? ""}</td>
                      <td data-titel={t("arten.fotos")} data-zahl="">
                        {zahl(a.photos)}
                      </td>
                      <td data-titel={t("oeffentlich.stand")}>
                        <span className="oeffentlich-stand">
                          {a.confirmed ? (
                            <Abzeichen art="erfolg">{t("oeffentlich.bestaetigt")}</Abzeichen>
                          ) : (
                            <Abzeichen art="automatisch">{t("oeffentlich.vorschlag")}</Abzeichen>
                          )}
                          {a.sensitive && (
                            <Abzeichen art="neutral" symbol={<ShieldCheck aria-hidden="true" />}>
                              {t("oeffentlich.sensibel")}
                            </Abzeichen>
                          )}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
        <section className="oeffentlich-abschnitt" aria-labelledby="oeffentlich-fotos">
          <h2 id="oeffentlich-fotos">{t("oeffentlich.fotos")}</h2>
          {d.photos.length === 0 ? (
            <p className="oeffentlich-hinweis">{t("oeffentlich.keineFotos")}</p>
          ) : (
            <div className="oeffentlich-fotos">
              {d.photos.map((f) => (
                <Fotokachel key={f.id} foto={f} zugang={zugang} />
              ))}
            </div>
          )}
        </section>
        <p className="oeffentlich-fuss">{t("oeffentlich.fuss")}</p>
      </>
    );
  }

  return (
    <div className="oeffentlich">
      {band && (
        <section className="hinweisband" aria-label={t("hinweisband.titel")}>
          {band}
        </section>
      )}
      <header className="oeffentlich-kopf">
        <span className="oeffentlich-marke">
          <Signet logo={instanz.data?.logo_svg} />
          {name}
        </span>
        <Sprachwahl />
      </header>
      <main className="oeffentlich-inhalt" aria-busy={ansicht.isPending}>
        {inhalt}
      </main>
    </div>
  );
}
