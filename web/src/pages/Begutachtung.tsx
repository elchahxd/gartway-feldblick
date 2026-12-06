import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Users } from "lucide-react";
import { useDeferredValue, useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router";
import { api } from "../api/client";
import { useSitzung } from "../api/sitzung";
import {
  GRUENDE,
  sitzungsStand,
  type Grund,
  type Kennzahl,
  type Pruefliste,
  type Pruefung,
} from "../begutachtung/typen";
import {
  Abzeichen,
  Auswahl,
  Chip,
  Meldung,
  Textfeld,
} from "../components/Grundbausteine";
import { Wert } from "../components/Daten";
import { useTelefon } from "../components/medien";
import { Tabelle, type Spalte } from "../components/Struktur";
import {
  FehlerZustand,
  KennzahlSkelett,
  LeerZustand,
  Skelett,
  ZeilenSkelett,
} from "../components/Zustaende";
import { useSprache, type Schluessel } from "../i18n";
import { useBrotkrumen } from "../shell/Pfad";
import { Gruende } from "../begutachtung/Gruende";
import { gruppeVon, type Fall } from "../begutachtung/typen";
import type { Projekt } from "./Projekte";
import { volksname } from "../i18n/artnamen";

/*
 * Prüfliste der Begutachtung. Wichtigste Fälle zuerst, mit dem Grund der Priorität, Filtern nach
 * Projekt, Grund und Taxon und dem Stand dieser Sitzung. Zweitprüfungen stehen darüber, sobald
 * die Vier-Augen-Prüfung eingeschaltet ist.
 */

export function fallPfad(
  projekt: string,
  fall: Fall,
  suche: URLSearchParams,
): string {
  const rest = suche.toString();
  return `/begutachtung/${projekt}/${fall.photo_id}/${fall.prediction.id}${rest ? `?${rest}` : ""}`;
}

export function useProjekte() {
  return useQuery({
    queryKey: ["projekte"],
    queryFn: () => api<Projekt[]>("/api/v1/projects"),
  });
}

export function usePruefliste(
  projekt: string | undefined,
  grund: string | null,
  taxon: string,
) {
  const parameter = new URLSearchParams({ limit: "200" });
  if (grund) parameter.set("reason", grund);
  if (taxon.trim().length >= 2) parameter.set("taxon", taxon.trim());
  return useQuery({
    queryKey: [
      "pruefliste",
      projekt,
      grund,
      taxon.trim().length >= 2 ? taxon.trim() : "",
    ],
    queryFn: () =>
      api<Pruefliste>(
        `/api/v1/projects/${projekt}/review/species?${parameter.toString()}`,
      ),
    enabled: Boolean(projekt),
  });
}

export { Gruende };

function Zweitpruefungen({
  eintraege,
  projekt,
}: {
  eintraege: Pruefung[];
  projekt: string;
}) {
  const { t, datumZeit } = useSprache();
  const { konto } = useSitzung();
  if (!eintraege.length) return null;
  return (
    <section
      className="tafel zweitpruefung"
      aria-labelledby="zweitpruefung-titel"
    >
      <h2 id="zweitpruefung-titel">
        <Users aria-hidden="true" />
        {t("pruefung.zweitTitel", { anzahl: eintraege.length })}
      </h2>
      <p className="leise">{t("pruefung.zweitText")}</p>
      <ul className="zweit-liste">
        {eintraege.map((p) => {
          const eigene = p.reviewer_id === konto?.id;
          return (
            <li key={p.id}>
              <span>
                <span className="art">
                  {p.after.name ?? t("pruefung.verworfen")}
                </span>{" "}
                <span className="leise">
                  {t(`pruefung.aktion.${p.action}` as Schluessel)} ·{" "}
                  {datumZeit(p.created_at)}
                </span>
              </span>
              {eigene ? (
                <Abzeichen art="neutral">
                  {t("pruefung.wartetAufZweite")}
                </Abzeichen>
              ) : (
                <Link
                  className="knopf"
                  data-art="zweit"
                  data-groesse="klein"
                  to={`/begutachtung/${projekt}/${p.photo_id}/${p.target_id}?pruefung=${p.id}`}
                >
                  {t("pruefung.zweitOeffnen")}
                </Link>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export function Begutachtung() {
  const { t, prozent, zahl, sprache } = useSprache();
  const telefon = useTelefon();
  const [suche, setzeSuche] = useSearchParams();
  const navigieren = useNavigate();
  useBrotkrumen([]);
  const ort = useLocation();
  const meldung = (ort.state as { ansage?: string } | null)?.ansage;
  const projekte = useProjekte();
  const projekt = suche.get("projekt") ?? projekte.data?.[0]?.id;
  const grund = (suche.get("grund") as Grund | null) ?? null;
  const [taxon, setzeTaxon] = useState(suche.get("taxon") ?? "");
  const taxonVerzoegert = useDeferredValue(taxon);
  const liste = usePruefliste(projekt, grund, taxonVerzoegert);
  const kennzahl = useQuery({
    queryKey: ["pruefliste", projekt, "kennzahl"],
    queryFn: () => api<Kennzahl>(`/api/v1/projects/${projekt}/review/metrics`),
    enabled: Boolean(projekt),
  });
  const [stand] = useState(sitzungsStand);

  /* Der Filter nach Taxon wandert in die Adresse, damit die Arbeitsansicht ihn übernimmt. */
  useEffect(() => {
    const wert = taxonVerzoegert.trim();
    if ((suche.get("taxon") ?? "") === wert) return;
    const neu = new URLSearchParams(suche);
    if (wert.length >= 2) neu.set("taxon", wert);
    else neu.delete("taxon");
    setzeSuche(neu, { replace: true });
  }, [taxonVerzoegert, suche, setzeSuche]);

  const setze = (name: string, wert: string | null) => {
    const neu = new URLSearchParams(suche);
    if (wert) neu.set(name, wert);
    else neu.delete(name);
    setzeSuche(neu, { replace: true });
  };
  const weiter = useMemo(() => {
    const neu = new URLSearchParams(suche);
    neu.delete("projekt");
    return neu;
  }, [suche]);

  const spalten: Spalte<Fall>[] = [
    {
      id: "foto",
      titel: t("pruefung.foto"),
      wert: (f) => f.file_name,
      anzeige: (f) => (
        <Link className="fall-verweis" to={fallPfad(projekt ?? "", f, weiter)}>
          <img
            src={`/api/v1/photos/${f.photo_id}/image/klein`}
            alt=""
            width={56}
            height={42}
            loading="lazy"
          />
          {f.file_name}
        </Link>
      ),
    },
    {
      id: "vorschlag",
      titel: t("pruefung.vorschlag"),
      wert: (f) => f.prediction.top?.canonical_name ?? "",
      anzeige: (f) =>
        f.prediction.top ? (
          <span>
            <span className="art">{f.prediction.top.canonical_name}</span>
            {volksname(f.prediction.top, sprache) && (
              <span className="leise">
                {" "}
                {volksname(f.prediction.top, sprache)}
              </span>
            )}
          </span>
        ) : (
          "–"
        ),
    },
    {
      id: "wahrscheinlichkeit",
      titel: t("pruefung.wert"),
      wert: (f) => f.prediction.top_probability,
      anzeige: (f) =>
        f.prediction.top_probability !== null ? (
          <Wert
            wert={f.prediction.top_probability}
            kalibriert={f.prediction.calibrated}
            leise={f.reasons.some((g) => gruppeVon(g) === "unsicher")}
          />
        ) : (
          ""
        ),
      zahl: true,
    },
    {
      id: "menge",
      titel: t("pruefung.menge"),
      wert: (f) => f.prediction.prediction_set.length,
      // Liegt die Menge über der Grenze, steht die Grenze daneben, damit der Grund nachvollziehbar ist.
      anzeige: (f) => (
        <span>
          {zahl(f.prediction.prediction_set.length)}
          {f.reasons.includes("menge_gross") && liste.data && (
            <span className="leise"> {t("pruefung.grenze", { grenze: zahl(liste.data.max_set_size) })}</span>
          )}
        </span>
      ),
      zahl: true,
    },
    {
      id: "gruende",
      titel: t("pruefung.gruende"),
      wert: (f) => f.reasons.join(" "),
      anzeige: (f) => (
        <Gruende gruende={f.reasons} stichprobe={f.random_sample} />
      ),
      sortierbar: false,
    },
    {
      id: "prioritaet",
      titel: t("pruefung.prioritaet"),
      wert: (f) => f.priority,
      anzeige: (f) => zahl(f.priority, 2),
      zahl: true,
    },
  ];

  if (projekte.isPending) {
    return (
      <div className="seite" aria-busy="true">
        <Skelett zeilen={6} hoehe={24} />
      </div>
    );
  }
  if (projekte.isError) {
    return (
      <div className="seite">
        <FehlerZustand
          fehler={projekte.error}
          erneut={() => void projekte.refetch()}
        />
      </div>
    );
  }
  if (!projekt) {
    return (
      <div className="seite">
        <h1>{t("navi.begutachtung")}</h1>
        <LeerZustand
          titel={t("pruefung.keinProjekt")}
          text={t("pruefung.keinProjektText")}
        />
      </div>
    );
  }

  const daten = liste.data;
  const offen = daten?.items ?? [];
  const stichprobe = kennzahl.data?.stichprobe;
  return (
    <div className="seite begutachtung-seite">
      <div className="seite-kopf">
        <div>
          <h1>{t("navi.begutachtung")}</h1>
          <p>{t("pruefung.einleitungKurz")}</p>
          <details className="kopf-erklaerung">
            <summary>{t("pruefung.erklaerungTitel")}</summary>
            <p>{t("pruefung.erklaerung")}</p>
          </details>
        </div>
        {offen.length > 0 && (
          <Link
            className="knopf"
            data-art="haupt"
            to={fallPfad(projekt, offen[0] as Fall, weiter)}
          >
            {t("pruefung.beginnen")}
            <ArrowRight aria-hidden="true" />
          </Link>
        )}
      </div>

      {/* Auf dem Telefon liegen die Filter in einer Klappe, damit der erste Fall sichtbar bleibt. */}
      <details className="filter-klappe" open={!telefon}>
        <summary>{t("pruefung.filter")}</summary>
        <div
          className="filterleiste"
          role="group"
          aria-label={t("pruefung.filter")}
        >
          <Auswahl
            beschriftung={t("pruefung.projekt")}
            value={projekt}
            onChange={(e) => setze("projekt", e.target.value)}
            optionen={(projekte.data ?? []).map((p) => ({
              wert: p.id,
              text: p.name,
            }))}
          />
          <div className="feld" role="group" aria-labelledby="grund-titel">
            <span className="feld-beschriftung" id="grund-titel">
              {t("pruefung.grund")}
            </span>
            <div className="reihe">
              {[null, ...GRUENDE].map((g) => (
                <Chip
                  key={g ?? "alle"}
                  gedrueckt={grund === g}
                  onClick={() => setze("grund", g)}
                >
                  {g ? t(`pruefgruppe.${g}` as Schluessel) : t("pruefung.alle")}
                </Chip>
              ))}
            </div>
          </div>
          <Textfeld
            beschriftung={t("pruefung.taxon")}
            type="search"
            value={taxon}
            placeholder={t("pruefung.taxonPlatzhalter")}
            onChange={(e) => setzeTaxon(e.target.value)}
          />
        </div>
      </details>

      {/* Ohne Liste gibt es keine Kennzahlen. Der Fehlerzustand darunter sagt dann, warum. */}
      {!liste.isError && (
        <dl
          className="kennzahlen"
          aria-label={t("pruefung.stand")}
          aria-busy={!daten || undefined}
        >
          <div>
            <dt>{t("pruefung.offen")}</dt>
            <dd>{daten ? zahl(daten.total) : <KennzahlSkelett />}</dd>
          </div>
          <div>
            <dt>{t("pruefung.sitzung")}</dt>
            <dd>{daten ? zahl(stand.length) : <KennzahlSkelett />}</dd>
          </div>
          <div>
            <dt>{t("pruefung.stichprobe")}</dt>
            <dd
              data-text={
                stichprobe?.anteil != null && stichprobe.intervall_95
                  ? undefined
                  : ""
              }
            >
              {!daten || !kennzahl.data ? (
                <KennzahlSkelett />
              ) : stichprobe?.anteil != null && stichprobe.intervall_95 ? (
                t("pruefung.stichprobeWert", {
                  anteil: prozent(stichprobe.anteil),
                  von: prozent(stichprobe.intervall_95[0]),
                  bis: prozent(stichprobe.intervall_95[1]),
                  anzahl: zahl(stichprobe.stichprobe),
                })
              ) : (
                t("pruefung.stichprobeLeer")
              )}
            </dd>
          </div>
          <div>
            <dt>{t("pruefung.vierAugen")}</dt>
            <dd data-text="">
              {daten ? (
                daten.four_eyes ? (
                  t("pruefung.vierAugenAn")
                ) : (
                  t("pruefung.vierAugenAus")
                )
              ) : (
                <KennzahlSkelett />
              )}
            </dd>
          </div>
        </dl>
      )}

      {meldung && <Meldung art="erfolg">{meldung}</Meldung>}
      {daten && (
        <Zweitpruefungen eintraege={daten.pending_second} projekt={projekt} />
      )}

      {liste.isPending ? (
        <ZeilenSkelett zeilen={6} />
      ) : liste.isError ? (
        <FehlerZustand
          fehler={liste.error}
          erneut={() => void liste.refetch()}
        />
      ) : offen.length === 0 ? (
        <LeerZustand
          titel={
            grund || taxon ? t("pruefung.leerGefiltert") : t("pruefung.leer")
          }
          text={t("pruefung.leerText")}
          aktion={
            grund || taxon ? (
              <button
                type="button"
                className="knopf"
                data-art="zweit"
                onClick={() => {
                  setzeTaxon("");
                  navigieren(`/begutachtung?projekt=${projekt}`, {
                    replace: true,
                  });
                }}
              >
                {t("pruefung.filterAufheben")}
              </button>
            ) : undefined
          }
        />
      ) : (
        <Tabelle
          spalten={spalten}
          zeilen={offen}
          schluessel={(f) => f.prediction.id}
          beschriftung={t("pruefung.liste")}
          start={{ spalte: "prioritaet", richtung: "descending" }}
          stapeln
        />
      )}
    </div>
  );
}
