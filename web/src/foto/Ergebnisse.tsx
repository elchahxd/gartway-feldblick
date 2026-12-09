import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ExternalLink,
  FileText,
  Info,
  MapPinOff,
  RefreshCw,
  ScanSearch,
  SplitSquareHorizontal,
  TriangleAlert,
} from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import { useSitzung } from "../api/sitzung";
import { Zettelstapel, type Zettel } from "../components/Bestimmungszettel";
import {
  Intervall,
  Legende,
  Wahrscheinlichkeiten,
  Wert,
  type Kandidat,
} from "../components/Daten";
import { Artpaar } from "../components/Artname";
import { Abzeichen, Knopf, Meldung } from "../components/Grundbausteine";
import { Dialog, Tabelle, type Spalte } from "../components/Struktur";
import {
  FehlerZustand,
  GpuWartezustand,
  LeerZustand,
  Skelett,
} from "../components/Zustaende";
import { useSprache, type Schluessel } from "../i18n";
import { datenfarbe, landfarbe } from "../karte/farben";
import { farbwert, Karte, type Farbe, type KartenEbene, type MerkmalEbene, type Umfang } from "../karte/Karte";
import { istGrob, kreis as ortskreis, kreisUmfang, ortshinweis } from "../karte/ortsunsicherheit";
import { grundTexte, JE_ART, pruefSymbol } from "../begutachtung/Gruende";
import { istUnsicher, pruefSchluessel } from "../begutachtung/typen";
import { ganzeProzente } from "./anteile";
import { Listenwahl, MarkierungBestimmen } from "./Artengruppen";
import { BildbeschreibungAbschnitt } from "./Bildbeschreibung";
import { Clusterbenennung, useClustername, useDeckungsklassen } from "./Clusterbenennung";
import { markenfarbe } from "./schichten";
import type {
  ArtErgebnis,
  ArtKandidat,
  Auftrag,
  Beleg,
  FotoDaten,
  KontextAntwort,
  Markierung,
  Steckbrief,
  Struktur,
  Text2,
  Zaehlung,
} from "./typen";
import { GEMESSENE_GRUPPE } from "./typen";
import { volksname } from "../i18n/artnamen";

/* --- Gemeinsames ------------------------------------------------------------------------- */

export function text(
  wert: Text2 | null | undefined,
  sprache: "de" | "en",
): string {
  return wert ? wert[sprache] : "";
}

function artName(
  k: Pick<ArtKandidat, "name_de" | "name_en">,
  sprache: "de" | "en",
): string | null {
  return volksname(k, sprache);
}

export function uebersetzt(
  t: (s: Schluessel) => string,
  schluessel: string,
  rueckfall: string,
): string {
  const wert = t(schluessel as Schluessel);
  return wert && wert !== schluessel ? wert : rueckfall;
}

/* Laufende oder wartende Analyse als ruhiger Zustand in reserviertem Raum. */
export function AnalyseStand({
  auftrag,
  erneut,
}: {
  auftrag: Auftrag;
  erneut?: () => void;
}) {
  const { t, zeit, prozent, sprache } = useSprache();
  /* Ohne GPU-Anbieter bedient ein ständiger Worker die Warteschlange GPU, oft auf der
     CPU. Dann wartet der Auftrag wie jeder andere und nicht auf eine GPU. Ist kein Worker
     verbunden, steht der Hinweis des Servers im gewöhnlichen Wartezustand. */
  const gpuGesteuert = auftrag.gpu?.state !== "ungesteuert";
  const ohneWorker = auftrag.status === "QUEUED" && !gpuGesteuert ? auftrag.gpu?.hint : null;
  if (auftrag.status === "QUEUED" && auftrag.queue === "GPU" && gpuGesteuert) {
    if (auftrag.gpu?.hint) {
      return (
        <div className="zustand" data-art="gpu" role="status">
          <div className="zustand-titel">{t("zustand.gpuWarten")}</div>
          <p className="zustand-text">
            {auftrag.gpu.hint[sprache] ?? t("analyse.gpuHinweis")}
          </p>
        </div>
      );
    }
    return (
      <GpuWartezustand
        position={auftrag.position ?? undefined}
        bereitGegen={
          auftrag.phase === "gpu_startet"
            ? auftrag.gpu?.expected_ready_at
            : null
        }
      />
    );
  }
  if (auftrag.status === "FAILED") {
    return (
      <div className="zustand" data-art="fehler" role="alert">
        <TriangleAlert aria-hidden="true" />
        <div className="zustand-titel">{t("analyse.fehlgeschlagen")}</div>
        <p className="zustand-text">
          {auftrag.error_message ?? auftrag.error_class ?? ""}
        </p>
        {erneut && (
          <Knopf art="zweit" groesse="klein" onClick={erneut}>
            {t("zustand.erneut")}
          </Knopf>
        )}
      </div>
    );
  }
  const laeuft = auftrag.status === "RUNNING";
  return (
    <div className="zustand" data-art="laeuft" role="status">
      <div className="zustand-titel">
        {laeuft ? t("analyse.laeuft") : t("analyse.wartet")}
      </div>
      <p className="zustand-text">
        {laeuft
          ? auftrag.progress
            ? t("analyse.fortschritt", { anteil: prozent(auftrag.progress) })
            : auftrag.started_at
              ? t("analyse.seit", { zeit: zeit(auftrag.started_at) })
              : null
          : ohneWorker
            ? (ohneWorker[sprache] ?? ohneWorker.de)
            : auftrag.position
              ? t("zustand.gpuPosition", { position: auftrag.position })
              : null}
      </p>
      <div className="zustand-fortschritt" aria-hidden="true">
        <span
          style={
            auftrag.progress
              ? { width: `${auftrag.progress * 100}%`, animation: "none" }
              : undefined
          }
        />
      </div>
    </div>
  );
}

/* Wählt den jüngsten Auftrag der genannten Arten. Offene Aufträge haben Vorrang. */
export function juengster(
  auftraege: Auftrag[] | undefined,
  arten: string[],
): Auftrag | undefined {
  const passend = (auftraege ?? []).filter((a) => arten.includes(a.kind));
  const offene = passend.filter(
    (a) => a.status === "QUEUED" || a.status === "RUNNING",
  );
  const liste = offene.length ? offene : passend;
  return [...liste].sort((a, b) => b.created_at.localeCompare(a.created_at))[0];
}

function Abschnitt({
  titel,
  aktion,
  children,
  id,
  rahmen,
}: {
  titel: string;
  aktion?: ReactNode;
  children: ReactNode;
  id?: string;
  /* Farbe der Rahmen dieser Gruppe im Foto, als Legende vor dem Titel. */
  rahmen?: string;
}) {
  return (
    <section className="ergebnis-abschnitt">
      <div className="ergebnis-kopf">
        <h2 id={id}>
          {rahmen && <span className="rahmen-farbe" style={{ borderColor: rahmen }} aria-hidden="true" />}
          {titel}
        </h2>
        {aktion}
      </div>
      {children}
    </section>
  );
}

function Merkmale({ eintraege }: { eintraege: [string, ReactNode][] }) {
  return (
    <dl className="merkmale">
      {eintraege.map(([name, wert]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>{wert}</dd>
        </div>
      ))}
    </dl>
  );
}

/* Wissenschaftlicher Name kursiv, der Autor aufrecht, wie in der Botanik üblich. */
function NameMitAutor({ name, vollstaendig }: { name: string; vollstaendig: string }) {
  const autor = vollstaendig.startsWith(name) ? vollstaendig.slice(name.length).trim() : "";
  if (!autor) return <span className="art">{vollstaendig}</span>;
  return (
    <>
      <span className="art">{name}</span> {autor}
    </>
  );
}

function Automatisch() {
  const { t } = useSprache();
  return <Abzeichen art="automatisch">{t("ergebnis.automatisch")}</Abzeichen>;
}

/* Kleine Karte mit einem Punkt oder einer Zelle, ohne Bedienelemente außer Zoom. */
function Minikarte({
  beschriftung,
  ebenen,
  mitte,
  quellen,
  spanne = 0.01,
  hoehe = 180,
  umfang,
}: {
  beschriftung: string;
  ebenen: KartenEbene[];
  mitte: { lat: number; lon: number };
  quellen?: string[];
  spanne?: number;
  hoehe?: number | string;
  /** Ausschnitt statt der Spanne um die Mitte, etwa der Kreis einer Ortsunsicherheit. */
  umfang?: Umfang;
}) {
  return (
    <div className="minikarte">
      <Karte
        beschriftung={beschriftung}
        ebenen={ebenen}
        umfang={
          umfang ?? [
            mitte.lon - spanne,
            mitte.lat - spanne * 0.6,
            mitte.lon + spanne,
            mitte.lat + spanne * 0.6,
          ]
        }
        quellen={quellen}
        hoehe={hoehe}
        gedaempft
      />
    </div>
  );
}

/*
 * Fundmeldungen aus den Belegen des Vorwissens. Die Zählungen je Art stammen aus der
 * Umkreissuche, die Punkte auf der Karte aus einzelnen Fundmeldungen der wahrscheinlichsten
 * Arten. Der farbige Punkt vor dem Namen verbindet beides.
 */
type Umkreisbeleg = Beleg & { content: { gesamt?: number; zaehlungen?: Record<string, number>; umkreis_km?: number } };

function Fundmeldungen({
  belege,
  kandidaten,
  erklaerung,
  farben,
}: {
  belege: string[];
  kandidaten: ArtKandidat[];
  erklaerung: string;
  farben: Map<number, string>;
}) {
  const { t, sprache, zahl, datum } = useSprache();
  // Anteile im Vorwissen sind oft kleiner als ein Prozent, deshalb mit Nachkommastellen.
  // Sehr kleine Anteile heißen „unter 0,1 %“ statt einer Null mit vielen Stellen.
  const anteil = (wert: number) => (wert < 0.001 ? `< ${zahl(0.1, 1)} %` : `${zahl(wert * 100, 1)} %`);
  const abfragen = useQueries({
    queries: belege.map((id) => ({
      queryKey: ["beleg", id],
      queryFn: () => api<Umkreisbeleg>(`/api/v1/evidence/${id}`),
    })),
  });
  if (abfragen.some((a) => a.isPending)) return <Skelett zeilen={2} />;
  const fehler = abfragen.find((a) => a.isError);
  if (fehler) {
    return (
      <p className="ergebnis-fein">
        {t("arten.fundmeldungenFehler")}{" "}
        <Knopf art="leise" onClick={() => abfragen.forEach((a) => void a.refetch())}>
          {t("zustand.erneut")}
        </Knopf>
      </p>
    );
  }
  const beleg = abfragen.map((a) => a.data).find((b) => b?.content.umkreis_km !== undefined && b.content.gesamt !== undefined);
  if (!beleg) return <p className="ergebnis-fein">{erklaerung}</p>;
  const gesamt = beleg.content.gesamt ?? 0;
  const zeilen = kandidaten.slice(0, 3).map((k) => ({ k, anzahl: beleg.content.zaehlungen?.[String(k.taxon_key)] ?? 0 }));
  const mitAnteil = zeilen.some(({ k }) => k.prior !== undefined);
  // Ohne Meldung im Umkreis entscheidet die Häufigkeit auf den gröberen Stufen. Das sagt ein Satz.
  const ohneOrt = zeilen.every(({ anzahl }) => anzahl === 0);
  return (
    <div className="fundmeldungen">
      <p className="ergebnis-fein">
        {gesamt === 0
          ? erklaerung
          : `${erklaerung} ${t("arten.fundmeldungenGesamt", { anzahl: zahl(gesamt), km: zahl(beleg.content.umkreis_km ?? 0) })}`}
      </p>
      {gesamt > 0 && (
        <table className="fundmeldungen-tabelle">
          <thead>
            <tr>
              <th scope="col">{t("arten.art")}</th>
              <th scope="col" className="zahl">{t("arten.meldungenUmkreis", { km: zahl(beleg.content.umkreis_km ?? 0) })}</th>
              {mitAnteil && <th scope="col" className="zahl">{t("arten.anteilVorwissen")}</th>}
            </tr>
          </thead>
          <tbody>
            {zeilen.map(({ k, anzahl }) => (
              <tr key={k.taxon_id}>
                <th scope="row">
                  <span className="fundart">
                    {farben.has(k.taxon_key) && (
                      <span className="fundpunkt" style={{ background: datenfarbe(farben.get(k.taxon_key) ?? "grau-500") }} aria-hidden="true" />
                    )}
                    <Artpaar wissenschaftlich={k.canonical_name} volksname={artName(k, sprache)} />
                  </span>
                </th>
                <td className="zahl">{zahl(anzahl)}</td>
                {mitAnteil && <td className="zahl">{k.prior !== undefined ? anteil(k.prior) : ""}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {mitAnteil && (
        <p className="ergebnis-fein">
          {t(ohneOrt ? "arten.anteilOhneOrt" : "arten.anteilErklaert", { anzahl: zahl(kandidaten.length) })}
        </p>
      )}
      <p className="ergebnis-fein">
        {t("arten.fundmeldungenQuelle", { quelle: beleg.source, lizenz: beleg.license ?? "", datum: datum(beleg.retrieved_at) })}
      </p>
    </div>
  );
}

/* Untergrenze für den Artvorschlag eines Clusters, siehe docs/entscheidungen.md. */
const VORSCHLAG_AB = 0.5;

/* --- Übersicht --------------------------------------------------------------------------- */

const AUFNAHMEARTEN = [
  "CLOSEUP",
  "TOPDOWN",
  "OBLIQUE",
  "LANDSCAPE",
  "AERIAL",
] as const;

export function Uebersicht({
  foto,
  auftrag,
  belegZeigen,
}: {
  foto: FotoDaten;
  auftrag?: Auftrag;
  belegZeigen: (id: string) => void;
}) {
  const { t, prozent, zahl, datumZeit } = useSprache();
  const werte = (foto.capture_kind_scores?.kombiniert ?? {}) as Record<
    string,
    number
  >;
  const kamera = foto.metadata?.kameramodell as string | undefined;
  const brennweite = foto.metadata?.brennweite_mm as number | undefined;
  const ort = foto.location;
  // Ein verallgemeinerter oder ungenauer Ort erscheint mit seinem Kreis, und die Karte zeigt
  // den ganzen Kreis statt der nächsten Umgebung des Punkts.
  const grob = ort && istGrob(foto.location_accuracy_m) ? foto.location_accuracy_m : null;
  const ortHinweis = grob === null ? null : ortshinweis({ t, zahl }, grob, foto.location_source);
  const punkt: KartenEbene[] = ort
    ? [
        ...(grob === null
          ? []
          : [
              {
                id: "unsicherheit",
                art: "flaechen" as const,
                daten: ortskreis(ort.lon, ort.lat, grob),
                farbe: farbwert("grau-700", "#363e3a"),
                deckkraft: 0.1,
                gestrichelt: true,
              },
            ]),
        {
          id: "foto",
          art: "punkte",
          daten: {
            type: "Feature",
            properties: {},
            geometry: { type: "Point", coordinates: [ort.lon, ort.lat] },
          },
          farbe: datenfarbe("akzent"),
          radius: 7,
        },
      ]
    : [];
  return (
    <div className="ergebnis-flaeche" data-reiter="uebersicht">
      <Abschnitt
        titel={t("foto.aufnahmeart")}
        id="uebersicht-art"
        aktion={foto.capture_kind_source === "MODEL" ? <Automatisch /> : null}
      >
        <div className="ergebnis-reserve">
          {foto.capture_kind ? (
            <>
              <p className="ergebnis-satz">
                <strong>
                  {t(`aufnahmeart.${foto.capture_kind}` as Schluessel)}
                </strong>
                {foto.capture_kind_confidence !== null &&
                  ` ${t("foto.mitWahrscheinlichkeit", { anteil: prozent(foto.capture_kind_confidence) })}`}
                {foto.capture_kind_source &&
                  foto.capture_kind_source !== "MODEL" &&
                  ` · ${uebersetzt(t, `zuordnungsquelle.${foto.capture_kind_source}`, foto.capture_kind_source)}`}
              </p>
              {Object.keys(werte).length > 0 && (
                <ol
                  className="kandidaten kandidaten-kompakt"
                  aria-label={t("foto.aufnahmeartWerte")}
                >
                  {AUFNAHMEARTEN.filter((a) => a in werte).map((a) => (
                    <li
                      className="kandidat"
                      key={a}
                      data-menge={a === foto.capture_kind || undefined}
                    >
                      <span className="kandidat-name">
                        {t(`aufnahmeart.${a}` as Schluessel)}
                      </span>
                      <span className="kandidat-wert">
                        {prozent(werte[a] ?? 0)}
                      </span>
                      <span className="balken" aria-hidden="true">
                        <span
                          style={{
                            width: `${Math.max((werte[a] ?? 0) * 100, 1)}%`,
                          }}
                        />
                      </span>
                    </li>
                  ))}
                </ol>
              )}
            </>
          ) : auftrag ? (
            <AnalyseStand auftrag={auftrag} />
          ) : (
            <p className="ergebnis-leer">{t("foto.aufnahmeartOffen")}</p>
          )}
        </div>
      </Abschnitt>
      <BildbeschreibungAbschnitt fotoId={foto.id} belegZeigen={belegZeigen} />
      <Abschnitt titel={t("foto.qualitaet")} id="uebersicht-qualitaet">
        {foto.quality_findings.length === 0 ? (
          <p className="ergebnis-leer">{t("foto.qualitaetOhneBefund")}</p>
        ) : (
          <ul className="befunde">
            {foto.quality_findings.map((b) => (
              <li key={b.code}>
                <Info aria-hidden="true" />
                <span>
                  {uebersetzt(t, `befund.${b.code}`, b.code)}
                  {b.wert !== undefined && b.schwelle !== undefined && (
                    <span className="befund-wert">
                      {" "}
                      {t("foto.befundWert", {
                        wert: zahl(b.wert, 1),
                        schwelle: zahl(b.schwelle, 1),
                      })}
                    </span>
                  )}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Abschnitt>
      <Abschnitt titel={t("foto.ortKarte")} id="uebersicht-ort">
        {ort ? (
          <>
            <Minikarte
              beschriftung={t("foto.ortKarte")}
              ebenen={punkt}
              mitte={ort}
              spanne={0.006}
              umfang={grob === null ? undefined : kreisUmfang(ort.lon, ort.lat, grob)}
            />
            {ortHinweis && (
              <p className="ort-hinweis" role="note">
                <Info aria-hidden="true" />
                <span>
                  <strong>{ortHinweis}</strong> {t("ort.kreisHinweis")}
                </span>
              </p>
            )}
            <p className="ergebnis-fein">
              {zahl(ort.lat, 5)}, {zahl(ort.lon, 5)}
              {foto.location_source &&
                ` · ${uebersetzt(t, `ortsquelle.${foto.location_source}`, foto.location_source)}`}
              {foto.location_accuracy_m !== null &&
                grob === null &&
                ` · ${t("foto.genauigkeit", { meter: zahl(foto.location_accuracy_m) })}`}
            </p>
          </>
        ) : (
          <p className="ergebnis-leer">
            <MapPinOff aria-hidden="true" /> {t("foto.ohneOrt")}
          </p>
        )}
      </Abschnitt>
      <Abschnitt titel={t("foto.angaben")} id="uebersicht-angaben">
        <Merkmale
          eintraege={[
            [
              t("foto.aufnahmezeit"),
              foto.captured_at
                ? datumZeit(foto.captured_at)
                : t("allgemein.unbekannt"),
            ],
            [t("foto.kamera"), kamera ?? t("allgemein.unbekannt")],
            ...(brennweite
              ? ([[t("foto.brennweite"), `${zahl(brennweite)} mm`]] as [
                  string,
                  ReactNode,
                ][])
              : []),
            [
              t("foto.groesse"),
              `${zahl(foto.width)} × ${zahl(foto.height)} px, ${zahl(foto.size_bytes / 1_000_000, 1)} MB`,
            ],
            [
              t("foto.lizenz"),
              uebersetzt(t, `lizenz.${foto.license}`, foto.license),
            ],
            [t("foto.urheber"), foto.creator ?? t("allgemein.unbekannt")],
            [t("foto.hochgeladen"), datumZeit(foto.created_at)],
            [t("foto.status"), t(`fotostatus.${foto.status}` as Schluessel)],
          ]}
        />
        <p className="ergebnis-fein">{t("foto.datensparsam")}</p>
      </Abschnitt>
    </div>
  );
}

/* --- Arten ------------------------------------------------------------------------------- */

function SteckbriefAnsicht({
  taxonId,
  kandidat,
}: {
  taxonId: number;
  kandidat: ArtKandidat;
}) {
  const { t, sprache, zahl, datum } = useSprache();
  const client = useQueryClient();
  const info = useQuery({
    queryKey: ["taxon", taxonId, "info"],
    queryFn: () => api<Steckbrief>(`/api/v1/taxa/${taxonId}/info`),
    refetchInterval: (q) => (q.state.data?.open_job ? 1500 : false),
  });
  const anfordern = useMutation({
    mutationFn: () =>
      api<{ job_id: string }>(`/api/v1/taxa/${taxonId}/info`, {
        methode: "POST",
      }),
    onSuccess: () =>
      void client.invalidateQueries({ queryKey: ["taxon", taxonId, "info"] }),
  });
  const quellen = info.data?.sources ?? {};
  const nieAbgefragt =
    info.data &&
    !info.data.open_job &&
    Object.values(quellen).every((q) => q.status === "nicht_abgefragt");
  useEffect(() => {
    if (nieAbgefragt && !anfordern.isPending && !anfordern.isSuccess)
      anfordern.mutate();
  }, [nieAbgefragt, anfordern]);
  const globi = quellen.globi?.summary as
    | {
        interaktionen?: {
          art: string;
          bezeichnung: Text2;
          partner_gesamt: number;
          partner: { name: string }[];
        }[];
      }
    | undefined;
  const interaktionen = (globi?.interaktionen ?? []).filter(
    (i) => i.partner_gesamt > 0,
  );
  return (
    <div
      className="steckbrief"
      aria-busy={info.isPending || Boolean(info.data?.open_job) || undefined}
    >
      <div className="steckbrief-name">
        <span className="art">{kandidat.canonical_name}</span>
        {artName(kandidat, sprache) && (
          <span className="kandidat-deutsch">{artName(kandidat, sprache)}</span>
        )}
      </div>
      <Merkmale
        eintraege={[
          [
            t("steckbrief.familie"),
            kandidat.family ?? t("allgemein.unbekannt"),
          ],
          [
            t("steckbrief.gattung"),
            kandidat.genus ? <span className="art">{kandidat.genus}</span> : t("allgemein.unbekannt"),
          ],
          [t("steckbrief.autor"), <NameMitAutor key="autor" name={kandidat.canonical_name} vollstaendig={kandidat.scientific_name} />],
          ...(info.data?.taxon.iucn_category
            ? ([
                [
                  t("steckbrief.gefaehrdung"),
                  t("steckbrief.laut", {
                    wert: info.data.taxon.iucn_category,
                    quelle: "IUCN",
                  }),
                ],
              ] as [string, ReactNode][])
            : []),
          ...(kandidat.protected
            ? ([[t("steckbrief.schutz"), t("steckbrief.geschuetzt")]] as [
                string,
                ReactNode,
              ][])
            : []),
        ]}
      />
      {info.isPending || info.data?.open_job || anfordern.isPending ? (
        <Skelett zeilen={3} hoehe={16} />
      ) : (
        <>
          <h3>{t("steckbrief.interaktionen")}</h3>
          {interaktionen.length ? (
            <ul className="interaktionen">
              {interaktionen.map((i) => (
                <li key={i.art}>
                  <span>{text(i.bezeichnung, sprache)}</span>
                  <span className="interaktion-partner">
                    {i.partner
                      .slice(0, 4)
                      .map((p) => p.name)
                      .join(", ")}
                    {i.partner_gesamt > 4
                      ? ` ${t("steckbrief.undWeitere", { anzahl: zahl(i.partner_gesamt - 4) })}`
                      : ""}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="ergebnis-fein">
              {t("steckbrief.keineInteraktionen")}
            </p>
          )}
          <ul className="quellenliste">
            {Object.entries(quellen).map(([name, q]) => (
              <li key={name} data-status={q.status}>
                <span className="quelle-name">
                  {uebersetzt(t, `quelle.${name}`, name)}
                </span>
                <span className="quelle-status">
                  {uebersetzt(t, `abruf.${q.status}`, q.status)}
                  {q.retrieved_at ? `, ${datum(q.retrieved_at)}` : ""}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
      <p className="steckbrief-verweise">
        <a
          href={`https://www.gbif.org/species/${kandidat.taxon_key}`}
          target="_blank"
          rel="noreferrer noopener"
        >
          {t("steckbrief.gbif")} <ExternalLink aria-hidden="true" />
        </a>
      </p>
    </div>
  );
}

function zuKandidaten(
  liste: ArtKandidat[],
  menge: ArtKandidat[],
  sprache: "de" | "en",
): Kandidat[] {
  const inMenge = new Set(menge.map((m) => m.taxon_id));
  // Mindestens acht Zeilen, dazu alle Arten der Menge und eine Art außerhalb. Arten der Menge mit
  // kleinen Werten stehen in der Liste gesammelt, so bleibt sie auch bei großen Mengen kurz.
  const zeilen = Math.max(8, menge.length + 1);
  return liste.slice(0, zeilen).map((k) => ({
    id: String(k.taxon_id),
    wissenschaftlich: k.canonical_name,
    deutsch: artName(k, sprache),
    wahrscheinlichkeit: k.probability,
    inMenge: inMenge.has(k.taxon_id),
  }));
}

/*
 * Farben der Fundmeldungen je Art in der Reihenfolge der Kandidaten. Umkreis, Zelle und
 * Prüfkreis sind neutral gezeichnet, damit Farbe auf der Karte nur Arten trägt.
 */
const FUNDFARBEN = ["daten-1", "daten-6", "daten-3"];

function fundfarben(vorwissen: ArtErgebnis["prior"]): Map<number, string> {
  return new Map((vorwissen.occurrences?.arten ?? []).map((a, i) => [a.taxon_key, FUNDFARBEN[i % FUNDFARBEN.length] ?? "grau-500"]));
}

/*
 * Abfragegebiet des Vorwissens mit Rasterzelle, Umkreis, Prüfkreis, Fundmeldungen der
 * wahrscheinlichsten Arten und Fotostandort. Der Reiter Arten zeigt es unter dem Vergleich,
 * breite Bildschirme zusätzlich unter dem Foto.
 */
export function Abfragegebiet({
  ergebnis: aktuell,
  foto,
  hoehe,
  kompakt = false,
}: {
  ergebnis: ArtErgebnis;
  foto: FotoDaten;
  hoehe?: number | string;
  kompakt?: boolean;
}) {
  const { t, zahl } = useSprache();
  const vorwissen = aktuell.prior;
  const zelle = vorwissen.cell;
  if (!zelle) return null;
  // Der Hinweis „keine Fundmeldung im Umkreis von 50 km“ prüft ein größeres Gebiet als das Vorwissen.
  const pruefkreis = aktuell.hints.some((h) => h.code === "kein_nachweis_50km");
  const halb = zelle.groesse_grad / 2;
  const struktur = datenfarbe("grau-600");
  const farben = fundfarben(vorwissen);
  const fundarten = vorwissen.occurrences?.arten ?? [];
  const namen = new Map(aktuell.candidates.map((k) => [k.taxon_key, k.canonical_name]));
  const gekuerzt = fundarten.some((a) => a.gezeigt < a.gesamt);
  const vorn = fundarten[0]?.taxon_key;
  const ebenen: KartenEbene[] = [
    {
      id: "zelle",
      art: "flaechen",
      daten: {
        type: "Feature",
        properties: {},
        geometry: {
          type: "Polygon",
          coordinates: [
            [
              [zelle.lon - halb, zelle.lat - halb],
              [zelle.lon + halb, zelle.lat - halb],
              [zelle.lon + halb, zelle.lat + halb],
              [zelle.lon - halb, zelle.lat + halb],
              [zelle.lon - halb, zelle.lat - halb],
            ],
          ],
        },
      },
      farbe: datenfarbe("grau-400"),
      rand: struktur,
      deckkraft: 0.22,
    },
    ...(vorwissen.radius_km
      ? [{ id: "umkreis", art: "linie" as const, daten: kreis(zelle.lat, zelle.lon, vorwissen.radius_km), farbe: struktur, gestrichelt: true }]
      : []),
    ...(pruefkreis
      ? [{ id: "pruefkreis", art: "linie" as const, daten: kreis(zelle.lat, zelle.lon, PRUEFKREIS_KM), farbe: datenfarbe("grau-400"), gestrichelt: true }]
      : []),
    ...(fundarten.length > 0
      ? [
          {
            id: "fundmeldungen",
            art: "punkte" as const,
            daten: {
              type: "FeatureCollection" as const,
              // Die wahrscheinlichste Art liegt oben und ist größer, damit sie zwischen den übrigen auffällt.
              features: [...(vorwissen.occurrences?.punkte ?? [])]
                .sort((a, b) => Number(a[3] === vorn) - Number(b[3] === vorn))
                .map(([lat, lon, , art]) => ({
                  type: "Feature" as const,
                  properties: { farbe: datenfarbe(farben.get(art) ?? "grau-500"), vorn: art === vorn },
                  geometry: { type: "Point" as const, coordinates: [lon, lat] },
                })),
            },
            farbe: ["get", "farbe"] as Farbe,
            radius: ["case", ["get", "vorn"], 5, 3] as MerkmalEbene["radius"],
            randbreite: 1,
          },
        ]
      : []),
    // Der Fotostandort bleibt im Browser. Er zeigt, wie grob die Rasterzelle der Abfrage ist.
    ...(foto.location
      ? [
          {
            id: "fotoort",
            art: "punkte" as const,
            daten: { type: "Feature" as const, properties: {}, geometry: { type: "Point" as const, coordinates: [foto.location.lon, foto.location.lat] } },
            farbe: datenfarbe("daten-8"),
            radius: 5,
          },
        ]
      : []),
  ];
  return (
    <div className="abfragegebiet">
      <Legende
        titel={t("arten.abfragegebiet")}
        eintraege={[
          ...fundarten.map((a) => ({
            farbe: datenfarbe(farben.get(a.taxon_key) ?? "grau-500"),
            form: "punkt" as const,
            text: (
              <span>
                <span className="art">{namen.get(a.taxon_key) ?? a.taxon_key}</span>{" "}
                {a.gesamt === 1 ? t("arten.legendeFundmeldungEins") : t("arten.legendeFundmeldungen", { anzahl: zahl(a.gesamt) })}
              </span>
            ),
          })),
          ...(vorwissen.radius_km
            ? [
                {
                  farbe: struktur,
                  form: "strich" as const,
                  text: t(vorwissen.used && vorwissen.level !== "umkreis" ? "arten.legendeUmkreisLeer" : "arten.legendeUmkreis", {
                    km: zahl(vorwissen.radius_km),
                  }),
                },
              ]
            : []),
          ...(pruefkreis ? [{ farbe: datenfarbe("grau-400"), form: "strich" as const, text: t("arten.legendePruefkreis", { km: zahl(PRUEFKREIS_KM) }) }] : []),
          { farbe: datenfarbe("grau-400"), text: t("arten.legendeZelle", { grad: zahl(zelle.groesse_grad, 2) }) },
          ...(foto.location ? [{ farbe: datenfarbe("daten-8"), form: "punkt" as const, text: t("arten.legendeFoto") }] : []),
        ]}
      />
      <Minikarte
        beschriftung={t("arten.abfragegebiet")}
        ebenen={ebenen}
        mitte={zelle}
        spanne={Math.max(vorwissen.radius_km ?? 10, pruefkreis ? PRUEFKREIS_KM : 0) / 70}
        hoehe={hoehe}
        quellen={fundarten.length > 0 ? [t("arten.fundpunkteQuelle")] : []}
      />
      {!kompakt && (
        <p className="ergebnis-fein">
          {t("arten.zelleHinweis", { grad: zahl(zelle.groesse_grad, 2) })}
          {gekuerzt ? ` ${t("arten.fundpunkteGekuerzt", { anzahl: zahl(Math.max(...fundarten.map((a) => a.gezeigt))) })}` : ""}
        </p>
      )}
    </div>
  );
}

export function Arten({
  ergebnisse,
  laedt,
  fehler,
  erneutLaden,
  auftrag,
  anfordern,
  fordertAn,
  gewaehlt,
  waehle,
  zettel,
  foto,
  karteUnterFoto = false,
}: {
  ergebnisse: ArtErgebnis[] | undefined;
  laedt: boolean;
  fehler: unknown;
  erneutLaden: () => void;
  auftrag?: Auftrag;
  anfordern: () => void;
  fordertAn: boolean;
  gewaehlt: string | null;
  waehle: (id: string | null) => void;
  zettel: Zettel[];
  foto: FotoDaten;
  karteUnterFoto?: boolean;
}) {
  const { t, sprache, prozent, zahl } = useSprache();
  const [ohneVorwissen, setzeOhneVorwissen] = useState(false);
  const [steckbriefFuer, setzeSteckbriefFuer] = useState<number | null>(null);
  const ganzes = ergebnisse?.find((e) => !e.region);
  const ausschnitte = (ergebnisse ?? []).filter((e) => e.region);
  const aktuell =
    (gewaehlt ? ergebnisse?.find((e) => e.id === gewaehlt) : undefined) ??
    ganzes ??
    ausschnitte[0];
  const offen =
    auftrag && (auftrag.status === "QUEUED" || auftrag.status === "RUNNING");

  if (laedt)
    return (
      <div className="ergebnis-flaeche">
        <Skelett zeilen={8} hoehe={20} />
      </div>
    );
  if (fehler)
    return (
      <div className="ergebnis-flaeche">
        <FehlerZustand fehler={fehler} erneut={erneutLaden} />
      </div>
    );
  if (!aktuell) {
    return (
      <div className="ergebnis-flaeche" data-reiter="arten">
        {auftrag && (offen || auftrag.status === "FAILED") ? (
          <AnalyseStand auftrag={auftrag} erneut={anfordern} />
        ) : (
          <LeerZustand
            symbol={<ScanSearch aria-hidden="true" />}
            titel={t("arten.keine")}
            text={t("arten.keineText")}
            aktion={
              <Knopf art="haupt" laedt={fordertAn} onClick={anfordern}>
                {t("arten.anfordern")}
              </Knopf>
            }
          />
        )}
      </div>
    );
  }
  const quelle =
    ohneVorwissen && aktuell.without_prior ? aktuell.without_prior : aktuell;
  const kandidaten = zuKandidaten(
    quelle.candidates,
    quelle.prediction_set,
    sprache,
  );
  const steckbriefKandidat =
    aktuell.candidates.find((k) => k.taxon_id === steckbriefFuer) ??
    aktuell.top ??
    aktuell.candidates[0];
  const vorwissen = aktuell.prior;
  // Der Stand der Kalibrierung steht schon an der Liste und im Satz zur Menge.
  const hinweise = aktuell.hints.filter((h) => h.code !== "nicht_kalibriert");
  const nameVon = (schluessel: number) =>
    [...aktuell.candidates, ...(aktuell.without_prior?.candidates ?? [])].find((k) => k.taxon_key === schluessel)
      ?.canonical_name ?? String(schluessel);
  const liste = (teile: string[]) => new Intl.ListFormat(sprache, { type: "conjunction" }).format(teile);
  // Hinweise je Art stehen in einer Zeile mit allen betroffenen Arten.
  const hinweisZeilen = hinweise.flatMap((h, i) => {
    if (JE_ART.has(h.code)) {
      if (hinweise.findIndex((g) => g.code === h.code) !== i) return [];
      const namen = [...new Set(hinweise.filter((g) => g.code === h.code).map((g) => nameVon(Number(g.taxon_key))))];
      return [{ code: h.code, text: t(`hinweis.${h.code}` as Schluessel, { art: liste(namen) }) }];
    }
    // Ein eingeschränktes Vorwissen nennt die Angaben, die gefehlt haben.
    const fehlt = Array.isArray(h.fehlt) ? h.fehlt.map((teil) => uebersetzt(t, `vorwissenTeil.${String(teil)}`, t("vorwissenTeil.andere"))) : [];
    const text =
      h.code === "vorwissen_verdraengt_bild"
        ? t("hinweis.vorwissen_verdraengt_bild", { art: nameVon(Number(h.bild_taxon_key)) })
        : h.code === "vorwissen_eingeschraenkt"
          ? t("hinweis.vorwissen_eingeschraenkt", { teile: liste(fehlt.length ? [...new Set(fehlt)] : [t("vorwissenTeil.andere")]) })
          : uebersetzt(t, `hinweis.${h.code}`, h.code);
    return [{ code: `${h.code}-${i}`, text }];
  });
  const vorwissenSatz = vorwissen.used
    ? t(vorwissen.level === "umkreis" ? "arten.vorwissenAngewandt" : "arten.vorwissenGebiet", {
        gebiet: vorwissen.level === "bundesland" ? (vorwissen.state ?? t("arten.bundeslandDesFotos")) : t("arten.ganzDeutschland"),
        gewicht: zahl(vorwissen.weight ?? 0, 2),
        radius: zahl(vorwissen.radius_km ?? 0),
        von: vorwissen.years?.[0] ?? "",
        bis: vorwissen.years?.[1] ?? "",
      })
    : t("arten.vorwissenNicht", {
        grund: uebersetzt(t, `vorwissengrund.${vorwissen.reason ?? vorwissen.status}`, vorwissen.reason ?? vorwissen.status),
      });
  return (
    <div className="ergebnis-flaeche" data-reiter="arten">
      {offen && auftrag && (
        <div className="ergebnis-hinweis">
          <AnalyseStand auftrag={auftrag} />
        </div>
      )}
      <div className="arten-kopf">
        <div className="arten-titel">
          {aktuell.region ? t("arten.ausschnitt") : t("arten.ganzesFoto")}
          {aktuell.region && (
            <Knopf art="leise" groesse="klein" onClick={() => waehle(null)}>
              {t("arten.zurueckGanzes")}
            </Knopf>
          )}
        </div>
        <div className="abzeichen-reihe">
          <Automatisch />
          {/* Für das ganze Foto steht der Zustand schon im Kopf der Seite. */}
          {aktuell.needs_review && aktuell.region && (
            <Abzeichen art={istUnsicher(aktuell.review_reasons) ? "unsicher" : "hinweis"} symbol={pruefSymbol(aktuell.review_reasons)}>
              {t(pruefSchluessel(aktuell.review_reasons))}
            </Abzeichen>
          )}
          {aktuell.status !== "PROPOSED" && (
            <Abzeichen art="erfolg">
              {t(`ergebnisstatus.${aktuell.status}` as Schluessel)}
            </Abzeichen>
          )}
        </div>
      </div>
      <Listenwahl wahl={aktuell.candidate_list} />
      {aktuell.needs_review && aktuell.review_reasons.length > 0 && (
        <Meldung art={istUnsicher(aktuell.review_reasons) ? "warnung" : "hinweis"}>
          {t("arten.grundSatz", {
            gruende: new Intl.ListFormat(sprache, { type: "conjunction" }).format(grundTexte(aktuell.review_reasons, aktuell.hints, t, nameVon, liste)),
          })}
        </Meldung>
      )}
      {aktuell.higher_rank && (
        <Meldung art="hinweis">
          {t("arten.hoehererRang", {
            rang: uebersetzt(
              t,
              `rang.${aktuell.higher_rank.rank}`,
              aktuell.higher_rank.rank,
            ),
            name: aktuell.higher_rank.name,
            anteil: prozent(aktuell.higher_rank.probability),
          })}
        </Meldung>
      )}
      <Wahrscheinlichkeiten
        kandidaten={kandidaten}
        niveau={aktuell.set_level}
        kalibriert={quelle.calibrated}
        verfahren={aktuell.set_method}
        beschriftung={t("arten.kandidaten")}
        mengeGroesse={quelle.prediction_set.length}
        titel={
          aktuell.without_prior
            ? t(ohneVorwissen ? "arten.listeOhne" : "arten.listeMit")
            : t("arten.kandidaten")
        }
        steuerung={
          aktuell.without_prior && (
            <label className="schalter">
              <input
                type="checkbox"
                checked={ohneVorwissen}
                onChange={(e) => setzeOhneVorwissen(e.target.checked)}
              />
              <span>{t("arten.ohneAnzeigen")}</span>
            </label>
          )
        }
      />
      <p className="mengen-satz">
        {text(quelle.set_sentence, sprache)}{" "}
        <Link to={aktuell.explanation_path}>{t("arten.wasHeisstDas")}</Link>
      </p>
      {aktuell.without_prior && (
        <Abschnitt titel={t("arten.vorwissen")} id="arten-vorwissen">
          {/* Auf schmalen Bildschirmen rollt die Tabelle seitlich, dafür braucht sie den Tastaturfokus. */}
          <div
            className="vergleich-tabelle"
            role="group"
            aria-label={t("arten.vergleich")}
            tabIndex={0}
          >
            <table>
              <thead>
                <tr>
                  <th scope="col">
                    <span className="nur-vorleser">{t("arten.groesse")}</span>
                  </th>
                  <th scope="col">{t("arten.ohne")}</th>
                  <th scope="col">{t("arten.mit")}</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <th scope="row">{t("arten.wahrscheinlichste")}</th>
                  <td>
                    {aktuell.without_prior.top ? (
                      <Artpaar wissenschaftlich={aktuell.without_prior.top.canonical_name} volksname={artName(aktuell.without_prior.top, sprache)} />
                    ) : (
                      t("allgemein.keine")
                    )}
                  </td>
                  <td>
                    {aktuell.top ? (
                      <Artpaar wissenschaftlich={aktuell.top.canonical_name} volksname={artName(aktuell.top, sprache)} />
                    ) : (
                      t("allgemein.keine")
                    )}
                  </td>
                </tr>
                <tr>
                  <th scope="row">{t("arten.wert")}</th>
                  <td className="zahl">
                    {aktuell.without_prior.top_probability !== null && (
                      <Wert wert={aktuell.without_prior.top_probability} kalibriert={aktuell.without_prior.calibrated} />
                    )}
                  </td>
                  <td className="zahl">
                    {aktuell.top_probability !== null && (
                      <Wert wert={aktuell.top_probability} kalibriert={aktuell.calibrated} />
                    )}
                  </td>
                </tr>
                <tr>
                  <th scope="row">{t("arten.mengengroesse")}</th>
                  <td className="zahl">
                    {zahl(aktuell.without_prior.prediction_set.length)}
                  </td>
                  <td className="zahl">
                    {zahl(aktuell.prediction_set.length)}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <p className="ergebnis-fein">{t("arten.vergleichMenge")}</p>
          {vorwissen.used ? (
            <Fundmeldungen
              belege={vorwissen.evidence}
              kandidaten={aktuell.candidates}
              erklaerung={vorwissenSatz}
              farben={fundfarben(vorwissen)}
            />
          ) : (
            <p className="ergebnis-fein">{vorwissenSatz}</p>
          )}
          {karteUnterFoto ? (
            <p className="ergebnis-fein">{t("arten.karteUnterFoto")}</p>
          ) : (
            <Abfragegebiet ergebnis={aktuell} foto={foto} hoehe={320} />
          )}
        </Abschnitt>
      )}
      {hinweise.length > 0 && (
        <Abschnitt titel={t("arten.hinweise")} id="arten-hinweise">
          <ul className="befunde">
            {hinweisZeilen.map((zeile) => (
              <li key={zeile.code}>
                <Info aria-hidden="true" />
                <span>{zeile.text}</span>
              </li>
            ))}
          </ul>
        </Abschnitt>
      )}
      {steckbriefKandidat && (
        <Abschnitt
          titel={t("arten.steckbrief")}
          id="arten-steckbrief"
          aktion={
            aktuell.candidates.length > 1 ? (
              <label className="feld-klein">
                <span className="nur-vorleser">
                  {t("arten.steckbriefFuer")}
                </span>
                <select
                  className="eingabe"
                  value={steckbriefKandidat.taxon_id}
                  onChange={(e) => setzeSteckbriefFuer(Number(e.target.value))}
                >
                  {aktuell.candidates.slice(0, 8).map((k) => (
                    <option key={k.taxon_id} value={k.taxon_id}>
                      {/* Optionen lassen keine Kursive zu. Der wissenschaftliche Name steht wie überall zuerst. */}
                      {artName(k, sprache) ? `${k.canonical_name}, ${artName(k, sprache)}` : k.canonical_name}
                    </option>
                  ))}
                </select>
              </label>
            ) : null
          }
        >
          <SteckbriefAnsicht
            taxonId={steckbriefKandidat.taxon_id}
            kandidat={steckbriefKandidat}
          />
        </Abschnitt>
      )}
      {zettel.length > 0 && (
        <Abschnitt titel={t("arten.bestimmungen")} id="arten-zettel">
          <Zettelstapel
            zettel={zettel}
            beschriftung={t("arten.bestimmungen")}
          />
        </Abschnitt>
      )}
      <Abschnitt titel={t("arten.ausschnitte")} id="arten-ausschnitte">
        {ausschnitte.length === 0 ? (
          <p className="ergebnis-fein">{t("arten.ausschnitteLeer")}</p>
        ) : (
          <ul className="ausschnitte">
            {ausschnitte.map((a) => (
              <li key={a.id}>
                <button
                  type="button"
                  className="ausschnitt-knopf"
                  aria-pressed={aktuell.id === a.id}
                  onClick={() => waehle(aktuell.id === a.id ? null : a.id)}
                >
                  {a.top ? (
                    <Artpaar wissenschaftlich={a.top.canonical_name} volksname={artName(a.top, sprache)} />
                  ) : (
                    t("allgemein.keine")
                  )}
                  <span className="ausschnitt-wert">
                    {a.top_probability !== null && <Wert wert={a.top_probability} kalibriert={a.calibrated} />}
                  </span>
                  <span className="ausschnitt-lage">
                    {a.region &&
                      t("arten.lage", {
                        x: zahl(a.region.x0),
                        y: zahl(a.region.y0),
                        breite: zahl(a.region.x1 - a.region.x0),
                        hoehe: zahl(a.region.y1 - a.region.y0),
                      })}
                    {a.candidate_list?.name && a.candidate_list.group !== GEMESSENE_GRUPPE && `, ${a.candidate_list.name}`}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
        <p className="ergebnis-fein">
          {t("arten.ausschnittHilfe", {
            breite: zahl(foto.width),
            hoehe: zahl(foto.height),
          })}
        </p>
      </Abschnitt>
    </div>
  );
}

/* Kreis als Linienzug, genau genug für eine Übersicht. */
const PRUEFKREIS_KM = 50;

function kreis(lat: number, lon: number, km: number): GeoJSON.Feature {
  const punkte: [number, number][] = [];
  for (let i = 0; i <= 64; i += 1) {
    const w = (i / 64) * Math.PI * 2;
    punkte.push([
      lon + (km / (111.32 * Math.cos((lat * Math.PI) / 180))) * Math.cos(w),
      lat + (km / 110.57) * Math.sin(w),
    ]);
  }
  return {
    type: "Feature",
    properties: {},
    geometry: { type: "LineString", coordinates: punkte },
  };
}

/* --- Zählung ----------------------------------------------------------------------------- */

export function Zaehlungen({
  zaehlungen,
  markierungen,
  laedt,
  fehler,
  erneutLaden,
  auftrag,
  anfordern,
  fordertAn,
  zusatz,
  bestimmen,
}: {
  zaehlungen: Zaehlung[] | undefined;
  markierungen: Markierung[] | undefined;
  laedt: boolean;
  fehler: unknown;
  erneutLaden: () => void;
  auftrag?: Auftrag;
  anfordern: () => void;
  fordertAn: boolean;
  /* Zählen nach Beispielen, unter den Zählungen. */
  zusatz?: ReactNode;
  /* Art im Rahmen einer Markierung bestimmen, für Gruppen mit eigener Kandidatenliste. Der Knopf
     steht beim Objekt, damit die Tabelle im Seitenfeld keine weitere Spalte braucht. */
  bestimmen?: { kann: (m: Markierung) => boolean; ausloesen: (m: Markierung) => void; laeuft: string | null };
}) {
  const { t, sprache, prozent, zahl } = useSprache();
  const offen =
    auftrag && (auftrag.status === "QUEUED" || auftrag.status === "RUNNING");
  if (laedt)
    return (
      <div className="ergebnis-flaeche">
        <Skelett zeilen={6} hoehe={24} />
      </div>
    );
  if (fehler)
    return (
      <div className="ergebnis-flaeche">
        <FehlerZustand fehler={fehler} erneut={erneutLaden} />
      </div>
    );
  const liste = zaehlungen ?? [];
  if (!liste.length) {
    return (
      <div className="ergebnis-flaeche" data-reiter="zaehlung">
        {auftrag && (offen || auftrag.status === "FAILED") ? (
          <AnalyseStand auftrag={auftrag} erneut={anfordern} />
        ) : (
          <LeerZustand
            symbol={<ScanSearch aria-hidden="true" />}
            titel={t("zaehlung.keine")}
            text={t("zaehlung.keineText")}
            aktion={
              <Knopf art="haupt" laedt={fordertAn} onClick={anfordern}>
                {t("zaehlung.anfordern")}
              </Knopf>
            }
          />
        )}
        {zusatz}
      </div>
    );
  }
  const spalten: Spalte<Markierung>[] = [
    {
      id: "art",
      titel: t("zaehlung.objekt"),
      wert: (m) => text(m.label_text, sprache),
      anzeige: (m) =>
        bestimmen?.kann(m) ? (
          <span className="markierung-objekt">
            {text(m.label_text, sprache)}
            <MarkierungBestimmen
              markierung={m}
              name={text(m.label_text, sprache)}
              laeuft={bestimmen.laeuft === m.id}
              bestimmen={bestimmen.ausloesen}
            />
          </span>
        ) : (
          text(m.label_text, sprache)
        ),
    },
    {
      id: "p",
      titel: t("zaehlung.wahrscheinlichkeit"),
      wert: (m) => m.probability ?? m.score ?? 0,
      anzeige: (m) => prozent(m.probability ?? m.score ?? 0),
      zahl: true,
    },
    {
      id: "herkunft",
      titel: t("zaehlung.herkunft"),
      wert: (m) => uebersetzt(t, `markenherkunft.${m.origin}`, m.origin),
    },
    {
      id: "status",
      titel: t("zaehlung.status"),
      wert: (m) => uebersetzt(t, `ergebnisstatus.${m.status}`, m.status),
    },
  ];
  const sichtbar = (markierungen ?? []).filter(
    (m) => m.above_threshold && m.status !== "REJECTED",
  );
  return (
    <div className="ergebnis-flaeche" data-reiter="zaehlung">
      {offen && auftrag && (
        <div className="ergebnis-hinweis">
          <AnalyseStand auftrag={auftrag} />
        </div>
      )}
      {liste.map((z) => (
        <Abschnitt
          key={z.id}
          titel={text(z.label, sprache)}
          id={`zaehlung-${z.id}`}
          aktion={<Automatisch />}
          rahmen={markenfarbe(z.group)}
        >
          <Intervall
            wert={z.corrected?.expected ?? z.automatic.expected}
            unten={z.corrected?.lower ?? z.automatic.lower}
            oben={z.corrected?.upper ?? z.automatic.upper}
            niveau={z.automatic.level}
            stellen={1}
            titel={t("zaehlung.erwartet")}
            kalibriert={z.calibrated}
            ohneStreuung={t("zaehlung.ohneStreuung")}
            beschriftung={t("zaehlung.anzahl", {
              objekt: text(z.label, sprache),
            })}
          />
          <p className="ergebnis-fein">
            {z.corrected
              ? t("zaehlung.korrigiert", {
                  bestaetigt: zahl(z.corrected.confirmed),
                  verworfen: zahl(z.corrected.rejected),
                })
              : `${t("zaehlung.markierungen", {
                  anzahl: zahl(z.automatic.above_threshold),
                  schwelle: prozent(z.automatic.display_threshold),
                })} ${t("zaehlung.erwartetErklaert")}`}{" "}
            {z.calibration_note && text(z.calibration_note, sprache)}
          </p>
          {z.density ? (
            <div className="dichte">
              <Intervall
                wert={(z.density.corrected ?? z.density.automatic).expected}
                unten={(z.density.corrected ?? z.density.automatic).lower}
                oben={(z.density.corrected ?? z.density.automatic).upper}
                niveau={z.density.level}
                stellen={2}
                einheit={t("zaehlung.jeQuadratmeter")}
                titel={t("zaehlung.dichte")}
                kalibriert={z.calibrated}
                ohneStreuung={t("zaehlung.ohneStreuung")}
                beschriftung={t("zaehlung.dichte")}
              />
              <details className="annahmen">
                <summary>
                  {t("zaehlung.annahmen", {
                    anzahl: z.density.assumptions.length,
                  })}
                </summary>
                <p className="ergebnis-fein">
                  {t(
                    z.density.source === "rahmen"
                      ? "zaehlung.flaecheRahmen"
                      : "zaehlung.flaecheProbe",
                    { flaeche: zahl(z.density.area_m2, 2) },
                  )}
                </p>
                <ul>
                  {z.density.assumptions.map((a, i) => (
                    <li key={i}>{text(a, sprache)}</li>
                  ))}
                </ul>
              </details>
            </div>
          ) : (
            <p className="ergebnis-fein">{t("zaehlung.ohneDichte")}</p>
          )}
          <p className="ergebnis-fein">
            {t("zaehlung.modell", {
              modell: z.model,
              revision: z.model_revision,
              methode: uebersetzt(
                t,
                `methode.${z.automatic.method}`,
                z.automatic.method,
              ),
            })}
          </p>
        </Abschnitt>
      ))}
      <Abschnitt
        titel={t("zaehlung.liste", { anzahl: zahl(sichtbar.length) })}
        id="zaehlung-liste"
      >
        {sichtbar.length ? (
          <Tabelle
            spalten={spalten}
            zeilen={sichtbar}
            schluessel={(m) => m.id}
            beschriftung={t("zaehlung.liste", {
              anzahl: zahl(sichtbar.length),
            })}
            start={{ spalte: "p", richtung: "descending" }}
          />
        ) : (
          <p className="ergebnis-fein">{t("zaehlung.keineMarkierungen")}</p>
        )}
      </Abschnitt>
      {zusatz}
    </div>
  );
}

/* --- Struktur ---------------------------------------------------------------------------- */

export function StrukturAnsicht({
  struktur,
  laedt,
  fehler,
  erneutLaden,
  auftrag,
  anfordern,
  fordertAn,
  karteSichtbar,
  karteUmschalten,
}: {
  struktur: Struktur | undefined;
  laedt: boolean;
  fehler: unknown;
  erneutLaden: () => void;
  auftrag?: Auftrag;
  anfordern: () => void;
  fordertAn: boolean;
  karteSichtbar: boolean;
  karteUmschalten: () => void;
}) {
  const { t, sprache, prozent, zahl, datumZeit } = useSprache();
  const darfBenennen = useSitzung().hatRolle("REVIEWER");
  const deckung = useDeckungsklassen();
  const clustername = useClustername();
  const offen =
    auftrag && (auftrag.status === "QUEUED" || auftrag.status === "RUNNING");
  if (laedt)
    return (
      <div className="ergebnis-flaeche">
        <Skelett zeilen={6} hoehe={24} />
      </div>
    );
  if (fehler)
    return (
      <div className="ergebnis-flaeche">
        <FehlerZustand fehler={fehler} erneut={erneutLaden} />
      </div>
    );
  if (!struktur) {
    return (
      <div className="ergebnis-flaeche" data-reiter="struktur">
        {auftrag && (offen || auftrag.status === "FAILED") ? (
          <AnalyseStand auftrag={auftrag} erneut={anfordern} />
        ) : (
          <LeerZustand
            symbol={<ScanSearch aria-hidden="true" />}
            titel={t("struktur.keine")}
            text={t("struktur.keineText")}
            aktion={
              <Knopf art="haupt" laedt={fordertAn} onClick={anfordern}>
                {t("struktur.anfordern")}
              </Knopf>
            }
          />
        )}
      </div>
    );
  }
  const vivid = struktur.library?.toLowerCase().includes("vividrgb");
  // Gerundete Anteile ergeben zusammen 100 %. Die Rundung gleicht nach den größten Resten ab.
  const ganz = ganzeProzente(struktur.clusters.map((c) => [c.index, c.area_fraction] as const));
  return (
    <div className="ergebnis-flaeche" data-reiter="struktur">
      {offen && auftrag && (
        <div className="ergebnis-hinweis">
          <AnalyseStand auftrag={auftrag} />
        </div>
      )}
      <Abschnitt
        titel={t("struktur.cluster")}
        id="struktur-cluster"
        aktion={
          <span className="abschnitt-aktionen">
            {struktur.files.clusters && (
              <Knopf
                art="leise"
                groesse="klein"
                symbol={<SplitSquareHorizontal aria-hidden="true" />}
                aria-pressed={karteSichtbar}
                onClick={karteUmschalten}
              >
                {t("struktur.karteZeigen")}
              </Knopf>
            )}
            <Automatisch />
          </span>
        }
      >
        <div
          className="anteilsbalken"
          role="img"
          aria-label={t("struktur.anteileBild")}
        >
          {struktur.clusters.map((c) => (
            <span
              key={c.index}
              style={{
                width: `${c.area_fraction * 100}%`,
                background: c.color,
              }}
            />
          ))}
        </div>
        <ol className="cluster-liste">
          {struktur.clusters.map((c) => {
            // Ein Vorschlag erscheint erst ab der Hälfte. Darunter wirkt er wie eine Bestimmung, ist aber keine.
            const vorschlag = c.suggestions[0] && c.suggestions[0].probability >= VORSCHLAG_AB ? c.suggestions[0] : undefined;
            return (
              <li key={c.index}>
                <span
                  className="cluster-farbe"
                  style={{ background: c.color }}
                  aria-hidden="true"
                />
                <span className="cluster-name">
                  {c.label_taxon_id !== null ? (
                    <span className="art">{clustername(c)}</span>
                  ) : (
                    clustername(c)
                  )}
                  <span className="ergebnis-fein">
                    {" "}
                    {t(c.label ? "struktur.vonFachleuten" : "struktur.unbenannt")}
                  </span>
                </span>
                <span className="cluster-anteil">
                  {t("struktur.anteilFlaeche", { anteil: prozent((ganz.get(c.index) ?? 0) / 100) })}
                </span>
                {vorschlag ? (
                  <span className="cluster-vorschlag">
                    {t("struktur.vorschlag")} <Artpaar wissenschaftlich={vorschlag.scientific_name} volksname={volksname(vorschlag, sprache)} />{" "}
                    <Wert wert={vorschlag.probability} kalibriert={vorschlag.calibrated} />
                  </span>
                ) : (
                  c.suggestions.length > 0 && <span className="cluster-vorschlag ergebnis-fein">{t("struktur.keinVorschlag")}</span>
                )}
              </li>
            );
          })}
        </ol>
        <p className="ergebnis-fein">
          {text(struktur.color_note, sprache)}{" "}
          {text(struktur.suggestion_note, sprache)}
        </p>
        {darfBenennen && (
          <details className="cluster-benennen">
            <summary>{t("struktur.benennen")}</summary>
            <Clusterbenennung struktur={struktur} klassen={deckung.data ?? []} />
          </details>
        )}
      </Abschnitt>
      {struktur.diversity_index !== null && (
        <Abschnitt
          titel={text(struktur.diversity_label, sprache)}
          id="struktur-kennwert"
        >
          <p className="kennwert">
            <span className="kennwert-zahl">
              {zahl(struktur.diversity_index, 2)}
            </span>
            <span className="ergebnis-fein">
              {t("struktur.kennwertSkala", {
                hoechstens: zahl(
                  Math.log(Math.max(struktur.clusters.length, 1)),
                  2,
                ),
                anzahl: zahl(struktur.clusters.length),
              })}
            </span>
          </p>
          <p className="ergebnis-fein">{t("struktur.kennwertErklaerung")}</p>
        </Abschnitt>
      )}
      {struktur.quality_note && (
        <Meldung art="hinweis">{text(struktur.quality_note, sprache)}</Meldung>
      )}
      <Abschnitt titel={t("struktur.parameter")} id="struktur-parameter">
        <Merkmale
          eintraege={[
            [
              t("struktur.modell"),
              `${struktur.encoder} (${struktur.encoder_revision})`,
            ],
            [
              t("struktur.bibliothek"),
              vivid ? (
                <a
                  href="https://github.com/masahiroryo-1988/vividRGB"
                  target="_blank"
                  rel="noreferrer noopener"
                >
                  {struktur.library} <ExternalLink aria-hidden="true" />
                </a>
              ) : (
                (struktur.library ?? t("struktur.eigen"))
              ),
            ],
            [
              t("struktur.verfahren"),
              `${uebersetzt(t, `verfahren.${struktur.method ?? ""}`, struktur.method ?? "")}, ${t("struktur.anzahl", { anzahl: struktur.clusters.length })}`,
            ],
            [
              t("struktur.qualitaet"),
              uebersetzt(
                t,
                `strukturqualitaet.${struktur.quality}`,
                struktur.quality,
              ),
            ],
            ...(struktur.patch_fraction !== null
              ? ([
                  [t("struktur.ausschnitte"), prozent(struktur.patch_fraction)],
                ] as [string, ReactNode][])
              : []),
            ...(struktur.flips !== null
              ? ([
                  [
                    t("struktur.spiegelung"),
                    struktur.flips ? t("allgemein.an") : t("allgemein.aus"),
                  ],
                ] as [string, ReactNode][])
              : []),
            ...(struktur.working_size
              ? ([
                  [
                    t("struktur.arbeitsgroesse"),
                    `${struktur.working_size[0]} × ${struktur.working_size[1]}`,
                  ],
                ] as [string, ReactNode][])
              : []),
            [
              t("struktur.geraet"),
              `${struktur.device.toUpperCase()}, ${t("struktur.sekunden", { sekunden: zahl(struktur.runtime_seconds, 1) })}`,
            ],
            [t("struktur.startwert"), String(struktur.seed)],
            [t("struktur.code"), struktur.code_version],
            [t("struktur.erstellt"), datumZeit(struktur.created_at)],
          ]}
        />
      </Abschnitt>
    </div>
  );
}

/* --- Kontext ----------------------------------------------------------------------------- */

export function KontextAnsicht({
  daten,
  laedt,
  fehler,
  erneutLaden,
  anfordern,
  fordertAn,
  oeffneBeleg,
}: {
  daten: KontextAntwort | undefined;
  laedt: boolean;
  fehler: unknown;
  erneutLaden: () => void;
  anfordern: () => void;
  fordertAn: boolean;
  oeffneBeleg: (id: string) => void;
}) {
  const { t, sprache, prozent, zahl, datum } = useSprache();
  if (laedt)
    return (
      <div className="ergebnis-flaeche">
        <Skelett zeilen={6} hoehe={24} />
      </div>
    );
  if (fehler)
    return (
      <div className="ergebnis-flaeche">
        <FehlerZustand fehler={fehler} erneut={erneutLaden} />
      </div>
    );
  if (!daten?.has_location) {
    return (
      <div className="ergebnis-flaeche" data-reiter="kontext">
        <LeerZustand
          symbol={<MapPinOff aria-hidden="true" />}
          titel={t("kontext.ohneOrt")}
          text={t("kontext.ohneOrtText")}
        />
      </div>
    );
  }
  const kontext = daten.context;
  if (!kontext) {
    return (
      <div className="ergebnis-flaeche" data-reiter="kontext">
        {daten.open_job ? (
          <div className="zustand" data-art="laeuft" role="status">
            <div className="zustand-titel">{t("analyse.wartet")}</div>
            <div className="zustand-fortschritt" aria-hidden="true">
              <span />
            </div>
          </div>
        ) : (
          <LeerZustand
            symbol={<ScanSearch aria-hidden="true" />}
            titel={t("kontext.keiner")}
            text={t("kontext.keinerText")}
            aktion={
              <Knopf art="haupt" laedt={fordertAn} onClick={anfordern}>
                {t("kontext.anfordern")}
              </Knopf>
            }
          />
        )}
      </div>
    );
  }
  const land = kontext.landcover;
  const anteile = Object.entries(land.anteile ?? {}).sort(
    (a, b) => b[1] - a[1],
  );
  const naechstes =
    "name" in kontext.nearest_protected_area
      ? kontext.nearest_protected_area
      : null;
  const vorschlag = kontext.habitat_suggestion;
  const belegFuer = (art: string) =>
    kontext.evidence.find((b) => b.kind === art);
  const landBeleg = belegFuer("LANDCOVER");
  return (
    <div className="ergebnis-flaeche" data-reiter="kontext">
      {daten.open_job && (
        <div className="ergebnis-hinweis">
          <div className="zustand" data-art="laeuft" role="status">
            <div className="zustand-titel">{t("kontext.wirdErneuert")}</div>
          </div>
        </div>
      )}
      {kontext.conflict && (
        <Meldung art="hinweis" titel={t("kontext.widerspruch")}>
          {kontext.conflict}
        </Meldung>
      )}
      <Abschnitt
        titel={t("kontext.landbedeckung", {
          meter: zahl(land.umkreis_m ?? 250),
        })}
        id="kontext-land"
        aktion={
          landBeleg ? (
            <Knopf
              art="leise"
              groesse="klein"
              symbol={<FileText aria-hidden="true" />}
              onClick={() => oeffneBeleg(landBeleg.id)}
            >
              {t("belege.oeffnen")}
            </Knopf>
          ) : null
        }
      >
        {land.status === "ok" ? (
          <>
            <p className="ergebnis-satz">
              {t("kontext.amOrt")}{" "}
              <strong>{text(land.klasse_name, sprache)}</strong>{" "}
              {t("kontext.laut", { quelle: land.quelle ?? "" })}
            </p>
            <div
              className="anteilsbalken"
              role="img"
              aria-label={t("kontext.anteileBild")}
            >
              {anteile.map(([klasse, anteil]) => (
                <span
                  key={klasse}
                  style={{
                    width: `${anteil * 100}%`,
                    background: landfarbe(Number(klasse)),
                  }}
                />
              ))}
            </div>
            <ul className="anteil-liste">
              {anteile.map(([klasse, anteil]) => (
                <li key={klasse}>
                  <span
                    className="cluster-farbe"
                    style={{ background: landfarbe(Number(klasse)) }}
                    aria-hidden="true"
                  />
                  <span>{text(land.namen?.[klasse], sprache) || klasse}</span>
                  <span className="cluster-anteil">{prozent(anteil)}</span>
                </li>
              ))}
            </ul>
            {land.am_rand_beschnitten && (
              <p className="ergebnis-fein">{t("kontext.beschnitten")}</p>
            )}
          </>
        ) : (
          <p className="ergebnis-leer">
            {uebersetzt(t, `abruf.${land.status}`, land.status)}
          </p>
        )}
      </Abschnitt>
      <Abschnitt titel={t("kontext.schutzgebiete")} id="kontext-schutz">
        {kontext.protected_areas.length ? (
          <ul className="schutz-liste">
            {kontext.protected_areas.map((g) => (
              <li key={g.id}>
                {t("kontext.liegtIn", { quelle: g.quelle, kategorie: text(g.kategorie_name, sprache), name: g.name })}
              </li>
            ))}
          </ul>
        ) : (
          <p className="ergebnis-fein">
            {t("kontext.inKeinem")}
            {naechstes &&
              ` ${t("kontext.naechstes", { name: naechstes.name, kategorie: text(naechstes.kategorie_name, sprache), abstand: zahl(naechstes.abstand_m ?? 0) })}`}
          </p>
        )}
        {kontext.protected_areas.length > 0 && naechstes && (
          <p className="ergebnis-fein">
            {t("kontext.naechstesWeiteres", {
              name: naechstes.name,
              kategorie: text(naechstes.kategorie_name, sprache),
              abstand: zahl(naechstes.abstand_m ?? 0),
            })}
          </p>
        )}
        {"status" in kontext.nearest_protected_area &&
          kontext.nearest_protected_area.status === "nicht_importiert" && (
            <p className="ergebnis-fein">{t("kontext.nichtImportiert")}</p>
          )}
      </Abschnitt>
      <Abschnitt titel={t("kontext.hoehe")} id="kontext-hoehe">
        <p className="ergebnis-fein">
          {kontext.elevation.wert_m !== null
            ? t("kontext.hoeheWert", {
                meter: zahl(kontext.elevation.wert_m),
                quelle: kontext.elevation.quelle ?? "",
              })
            : uebersetzt(
                t,
                `hoehe.${kontext.elevation.status}`,
                kontext.elevation.status,
              )}
        </p>
      </Abschnitt>
      <Abschnitt
        titel={t("kontext.lebensraum")}
        id="kontext-lebensraum"
        aktion={vorschlag ? <Automatisch /> : null}
      >
        {vorschlag ? (
          <>
            <p className="ergebnis-satz">
              <strong>
                {text(daten.labels[vorschlag.vorschlag], sprache) ||
                  vorschlag.vorschlag}
              </strong>{" "}
              {t("foto.mitWahrscheinlichkeit", {
                anteil: prozent(vorschlag.wahrscheinlichkeit),
              })}
            </p>
            {kontext.comparison && (
              <p className="ergebnis-fein">
                {kontext.comparison.status === "widerspruch"
                  ? t("kontext.passtNicht", {
                      passend: kontext.comparison.passende_lebensraeume
                        .map((l) => text(daten.labels[l], sprache) || l)
                        .join(", "),
                    })
                  : t("kontext.passt")}
              </p>
            )}
            <p className="ergebnis-fein">
              {t("kontext.modell", {
                modell: vorschlag.modell,
                revision: vorschlag.revision,
              })}
            </p>
          </>
        ) : (
          <p className="ergebnis-fein">{t("kontext.ohneVorschlag")}</p>
        )}
      </Abschnitt>
      <Abschnitt
        titel={t("kontext.quellen")}
        id="kontext-quellen"
        aktion={
          <Knopf
            art="leise"
            groesse="klein"
            symbol={<RefreshCw aria-hidden="true" />}
            laedt={fordertAn}
            onClick={anfordern}
          >
            {t("kontext.neu")}
          </Knopf>
        }
      >
        <ul className="quellenliste">
          {kontext.sources.map((q) => (
            <li key={q.source}>
              <span className="quelle-name">{q.source}</span>
              <span className="quelle-status">{q.license}</span>
            </li>
          ))}
        </ul>
        <p className="ergebnis-fein">
          {t("kontext.erhoben", { datum: datum(kontext.created_at) })}
        </p>
      </Abschnitt>
    </div>
  );
}

/* --- Belege ------------------------------------------------------------------------------ */

export function BelegDialog({
  id,
  schliessen,
}: {
  id: string | null;
  schliessen: () => void;
}) {
  const { t, datumZeit } = useSprache();
  const beleg = useQuery({
    queryKey: ["beleg", id],
    queryFn: () => api<Beleg & { content: unknown }>(`/api/v1/evidence/${id}`),
    enabled: Boolean(id),
  });
  return (
    <Dialog
      offen={Boolean(id)}
      schliessen={schliessen}
      titel={beleg.data?.title ?? t("belege.beleg")}
      fuss={
        <Knopf art="zweit" onClick={schliessen}>
          {t("aktion.schliessen")}
        </Knopf>
      }
    >
      {beleg.isPending ? (
        <Skelett zeilen={4} hoehe={18} />
      ) : beleg.isError ? (
        <FehlerZustand
          fehler={beleg.error}
          erneut={() => void beleg.refetch()}
        />
      ) : (
        <div className="beleg-detail">
          <Merkmale
            eintraege={[
              [t("belege.quelle"), beleg.data.source],
              [
                t("belege.art"),
                uebersetzt(t, `belegart.${beleg.data.kind}`, beleg.data.kind),
              ],
              [
                t("belege.lizenz"),
                beleg.data.license ?? t("allgemein.unbekannt"),
              ],
              [t("belege.abruf"), datumZeit(beleg.data.retrieved_at)],
              [
                t("belege.pruefsumme"),
                <code key="sha">{beleg.data.sha256.slice(0, 16)}</code>,
              ],
            ]}
          />
          <h3>{t("belege.zitierweise")}</h3>
          <p className="beleg-zitat">{beleg.data.citation}</p>
          {beleg.data.url && (
            <p>
              <a
                href={beleg.data.url}
                target="_blank"
                rel="noreferrer noopener"
                className="beleg-adresse"
              >
                {t("belege.adresse")} <ExternalLink aria-hidden="true" />
              </a>
            </p>
          )}
          <details>
            <summary>{t("belege.inhalt")}</summary>
            <pre className="beleg-inhalt">
              {JSON.stringify(beleg.data.content, null, 2)}
            </pre>
          </details>
        </div>
      )}
    </Dialog>
  );
}

export function Belege({
  belege,
  laedt,
  fehler,
  erneutLaden,
  oeffnen,
}: {
  belege: Beleg[] | undefined;
  laedt: boolean;
  fehler: unknown;
  erneutLaden: () => void;
  oeffnen: (id: string) => void;
}) {
  const { t, datumZeit } = useSprache();
  const gruppen = useMemo(() => {
    const karte = new Map<string, Beleg[]>();
    for (const b of belege ?? [])
      karte.set(b.kind, [...(karte.get(b.kind) ?? []), b]);
    return [...karte.entries()];
  }, [belege]);
  if (laedt)
    return (
      <div className="ergebnis-flaeche">
        <Skelett zeilen={6} hoehe={24} />
      </div>
    );
  if (fehler)
    return (
      <div className="ergebnis-flaeche">
        <FehlerZustand fehler={fehler} erneut={erneutLaden} />
      </div>
    );
  if (!belege?.length) {
    return (
      <div className="ergebnis-flaeche" data-reiter="belege">
        <LeerZustand
          symbol={<FileText aria-hidden="true" />}
          titel={t("belege.keine")}
          text={t("belege.keineText")}
        />
      </div>
    );
  }
  return (
    <div className="ergebnis-flaeche" data-reiter="belege">
      <p className="ergebnis-fein">{t("belege.einleitung")}</p>
      {gruppen.map(([art, liste]) => (
        <Abschnitt
          key={art}
          titel={uebersetzt(t, `belegart.${art}`, art)}
          id={`belege-${art}`}
        >
          <ul className="beleg-liste">
            {liste.map((b) => (
              <li key={b.id} className="beleg">
                <div className="beleg-kopf">
                  <span className="beleg-titel">{b.title}</span>
                  <Knopf
                    art="leise"
                    groesse="klein"
                    onClick={() => oeffnen(b.id)}
                    aria-label={t("belege.oeffnenFuer", { titel: b.title })}
                  >
                    {t("belege.oeffnen")}
                  </Knopf>
                </div>
                <p className="beleg-zeile">
                  {b.source} · {b.license ?? t("allgemein.unbekannt")} ·{" "}
                  {t("belege.abgerufen", { zeit: datumZeit(b.retrieved_at) })}
                </p>
                {b.uses && (
                  <p className="beleg-zeile">
                    {t("belege.verwendet")}{" "}
                    {b.uses
                      .map((u) => uebersetzt(t, `belegzweck.${u}`, u))
                      .join(", ")}
                  </p>
                )}
              </li>
            ))}
          </ul>
        </Abschnitt>
      ))}
    </div>
  );
}

/* --- Verlauf ----------------------------------------------------------------------------- */

export function Verlauf({
  auftraege,
  laedt,
  fehler,
  erneutLaden,
}: {
  auftraege: Auftrag[] | undefined;
  laedt: boolean;
  fehler: unknown;
  erneutLaden: () => void;
}) {
  const { t, zahl, datumZeit } = useSprache();
  if (laedt)
    return (
      <div className="ergebnis-flaeche">
        <Skelett zeilen={6} hoehe={24} />
      </div>
    );
  if (fehler)
    return (
      <div className="ergebnis-flaeche">
        <FehlerZustand fehler={fehler} erneut={erneutLaden} />
      </div>
    );
  const liste = auftraege ?? [];
  const spalten: Spalte<Auftrag>[] = [
    {
      id: "art",
      titel: t("verlauf.analyse"),
      wert: (a) => uebersetzt(t, `auftragsart.${a.kind}`, a.kind),
    },
    {
      id: "stand",
      titel: t("verlauf.stand"),
      wert: (a) => a.phase,
      anzeige: (a) => (
        <Abzeichen
          art={
            a.status === "SUCCEEDED"
              ? "erfolg"
              : a.status === "FAILED"
                ? "fehler"
                : a.status === "CANCELLED"
                  ? "neutral"
                  : "hinweis"
          }
        >
          {uebersetzt(t, `phase.${a.phase}`, a.phase)}
        </Abzeichen>
      ),
    },
    {
      id: "modell",
      titel: t("verlauf.modell"),
      wert: (a) =>
        Object.entries(a.model_versions)
          .map(([m, r]) => `${m} ${r}`)
          .join(", "),
      sortierbar: false,
    },
    {
      id: "warten",
      titel: t("verlauf.warten"),
      wert: (a) => a.wait_seconds ?? 0,
      anzeige: (a) =>
        a.wait_seconds !== null ? `${zahl(a.wait_seconds, 1)} s` : "",
      zahl: true,
    },
    {
      id: "laufzeit",
      titel: t("verlauf.laufzeit"),
      wert: (a) => a.run_seconds ?? 0,
      anzeige: (a) =>
        a.run_seconds !== null ? `${zahl(a.run_seconds, 1)} s` : "",
      zahl: true,
    },
    {
      id: "gpu",
      titel: t("verlauf.gpu"),
      wert: (a) => a.gpu_seconds,
      anzeige: (a) => (a.gpu_seconds ? `${zahl(a.gpu_seconds, 1)} s` : ""),
      zahl: true,
    },
    {
      id: "zeit",
      titel: t("verlauf.angelegt"),
      wert: (a) => a.created_at,
      anzeige: (a) => datumZeit(a.created_at),
    },
  ];
  const gpuSumme = liste.reduce((s, a) => s + a.gpu_seconds, 0);
  const kosten = liste.reduce((s, a) => s + (a.cost_eur ?? 0), 0);
  return (
    <div className="ergebnis-flaeche" data-reiter="verlauf">
      <p className="ergebnis-fein">
        {t("verlauf.summe", {
          anzahl: zahl(liste.length),
          gpu: zahl(gpuSumme, 1),
          kosten: zahl(kosten, 2),
        })}
      </p>
      <Tabelle
        spalten={spalten}
        zeilen={liste}
        schluessel={(a) => a.job_id}
        beschriftung={t("verlauf.titel")}
        start={{ spalte: "zeit", richtung: "descending" }}
      />
    </div>
  );
}
