import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Database, ImageOff } from "lucide-react";
import { Link, useParams, useSearchParams } from "react-router";
import { api } from "../api/client";
import { FehlerZustand, LeerZustand, Skelett } from "../components/Zustaende";
import { useSprache } from "../i18n";
import { useBrotkrumen } from "../shell/Pfad";
import { ablaufName, Pruefartabzeichen, useLaeufe } from "./gemeinsam";
import { Leitwert, Statusabzeichen } from "./Laeufe";
import { Markdown } from "./Markdown";
import type { Dokument, Pruefsatz, PruefsatzDetail, Stichprobeneintrag } from "./typen";

/* Anteile einer Verteilung als ruhiger gestapelter Balken mit Beschriftung darunter. */
function Verteilung({ werte, beschriftung }: { werte: Record<string, number>; beschriftung: string }) {
  const { zahl, prozent } = useSprache();
  const summe = Object.values(werte).reduce((a, b) => a + b, 0) || 1;
  const eintraege = Object.entries(werte).sort((a, b) => b[1] - a[1]);
  return (
    <figure className="verteilung" aria-label={beschriftung}>
      <span className="verteilung-balken" aria-hidden="true">
        {eintraege.map(([name, n], i) => (
          <span key={name} data-index={i % 8} style={{ flexGrow: n }} />
        ))}
      </span>
      <figcaption>
        <ul>
          {eintraege.map(([name, n], i) => (
            <li key={name}>
              <span className="verteilung-marke" data-index={i % 8} aria-hidden="true" />
              {name} <span className="leise">{`${zahl(n)} (${prozent(n / summe, 0)})`}</span>
            </li>
          ))}
        </ul>
      </figcaption>
    </figure>
  );
}

function teile(t: ReturnType<typeof useSprache>["t"], splits: Record<string, number>) {
  return t("pruefsaetze.aufteilung", { kalibrierung: splits.CALIBRATION ?? 0, pruefung: splits.TEST ?? 0 });
}

/* Feste Stichprobe über alle Klassen, damit sichtbar wird, woran gemessen wird. */
function Stichprobe({ pruefsatz }: { pruefsatz: PruefsatzDetail }) {
  const { t } = useSprache();
  const abfrage = useQuery({
    queryKey: ["qualitaet", "pruefsatz", pruefsatz.id, "stichprobe"],
    queryFn: () => api<Stichprobeneintrag[]>(`/api/v1/quality/datasets/${pruefsatz.id}/items?limit=12`),
  });
  const beschriftung = (e: Stichprobeneintrag) => (pruefsatz.kind === "CAPTURE_KIND" ? t(`aufnahmeart.${e.label}` as Parameters<typeof t>[0]) : e.label);
  return (
    <section className="tafel" aria-labelledby="stichprobe-titel">
      <h2 id="stichprobe-titel">{t("pruefsaetze.stichprobe")}</h2>
      <p className="abschnitt-text">{t("pruefsaetze.stichprobeText")}</p>
      {abfrage.isPending ? (
        <Skelett zeilen={2} hoehe={120} />
      ) : abfrage.isError ? (
        <FehlerZustand fehler={abfrage.error} erneut={() => void abfrage.refetch()} />
      ) : abfrage.data.length === 0 ? (
        <LeerZustand titel={t("pruefsaetze.stichprobeLeer")} />
      ) : (
        <ul className="fehlergalerie stichprobe">
          {abfrage.data.map((e) => (
            <li key={e.id}>
              <figure>
                {e.image ? (
                  <img src={`/api/v1/quality/items/${e.id}/image`} alt={t("pruefsaetze.bildAlt", { name: beschriftung(e), eintrag: e.entry })} loading="lazy" />
                ) : (
                  <span className="fehlergalerie-ohne">
                    <ImageOff aria-hidden="true" />
                    {t("bericht.ohneBild")}
                  </span>
                )}
                <figcaption>
                  <span className="stichprobe-name">{beschriftung(e)}</span>
                  <span className="fehler-nachweis">
                    {[t(`pruefsaetze.teil_${e.split}`), e.creator, e.license].filter(Boolean).join(", ")}
                  </span>
                </figcaption>
              </figure>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function PruefsaetzeBereich() {
  const { t, zahl } = useSprache();
  const abfrage = useQuery({ queryKey: ["qualitaet", "pruefsaetze"], queryFn: () => api<Pruefsatz[]>("/api/v1/quality/datasets") });
  if (abfrage.isPending) return <Skelett zeilen={5} hoehe={72} />;
  if (abfrage.isError) return <FehlerZustand fehler={abfrage.error} erneut={() => void abfrage.refetch()} />;
  if (abfrage.data.length === 0) return <LeerZustand titel={t("pruefsaetze.leer")} text={t("pruefsaetze.leerText")} />;
  return (
    <section className="abschnitt" aria-labelledby="pruefsaetze-titel">
      <div className="abschnitt-kopf">
        <div>
          <h2 id="pruefsaetze-titel">{t("pruefsaetze.titel")}</h2>
          <p className="abschnitt-text">{t("pruefsaetze.text")}</p>
        </div>
      </div>
      <ul className="pruefsatz-liste">
        {abfrage.data.map((d) => (
          <li key={d.id}>
            <Link to={`/qualitaet/pruefsaetze/${d.id}`} className="pruefsatz-karte">
              <span className="pruefsatz-symbol" aria-hidden="true">
                <Database />
              </span>
              <span className="pruefsatz-text">
                <span className="pruefsatz-name">{d.name}</span>
                <code>
                  {d.slug}@{d.version}
                </code>
                <span className="leise">
                  {t("pruefsaetze.zeile", { anzahl: zahl(d.item_count), aufteilung: teile(t, d.splits), ablaeufe: d.workflows.map((w) => ablaufName(t, w)).join(", ") })}
                </span>
              </span>
              <span className="pruefsatz-lizenzen">
                {Object.keys(d.licenses).map((l) => (
                  <code key={l}>{l}</code>
                ))}
              </span>
              <ArrowRight aria-hidden="true" className="pruefsatz-pfeil" />
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function PruefsatzAnsicht() {
  const { pruefsatzId = "" } = useParams();
  const { t, zahl, datumZeit } = useSprache();
  const abfrage = useQuery({ queryKey: ["qualitaet", "pruefsatz", pruefsatzId], queryFn: () => api<PruefsatzDetail>(`/api/v1/quality/datasets/${pruefsatzId}`) });
  const blatt = abfrage.data?.datasheet;
  const datenblatt = useQuery({
    queryKey: ["qualitaet", "dokument", blatt],
    queryFn: () => api<Dokument>(`/api/v1/quality/documents?path=${encodeURIComponent(blatt ?? "")}`),
    enabled: Boolean(blatt),
  });
  const laeufe = useLaeufe();
  useBrotkrumen([{ text: t("qualitaet.bereich_pruefsaetze"), ziel: "/qualitaet/pruefsaetze" }, { text: abfrage.data?.slug ?? "" }]);
  if (abfrage.isPending) return <Skelett zeilen={6} hoehe={40} />;
  if (abfrage.isError) return <FehlerZustand fehler={abfrage.error} erneut={() => void abfrage.refetch()} />;
  const d = abfrage.data;
  const eigene = (laeufe.data ?? []).filter((l) => l.dataset?.id === d.id).slice(0, 6);
  return (
    <div className="pruefsatz-ansicht">
      <div className="seite-kopf">
        <div>
          <p className="seite-oberzeile">{t("pruefsaetze.oberzeile")}</p>
          <h1>{d.name}</h1>
          <p>
            <code>
              {d.slug}@{d.version}
            </code>{" "}
            · {t(`pruefsatzart.${d.kind}` as Parameters<typeof t>[0])} · {t("pruefsaetze.geladen", { zeit: datumZeit(d.created_at) })}
          </p>
        </div>
      </div>
      <dl className="kennzahlen" aria-label={t("pruefsaetze.kennzahlen")}>
        <div>
          <dt>{t("pruefsaetze.eintraege")}</dt>
          <dd>{zahl(d.item_count)}</dd>
        </div>
        <div>
          <dt>{t("pruefsaetze.kalibrierteil")}</dt>
          <dd>{zahl(d.splits.CALIBRATION ?? 0)}</dd>
        </div>
        <div>
          <dt>{t("pruefsaetze.pruefteil")}</dt>
          <dd>{zahl(d.splits.TEST ?? 0)}</dd>
        </div>
        <div>
          <dt>{t("pruefsaetze.klassen")}</dt>
          <dd>{zahl(d.classes)}</dd>
        </div>
        <div>
          <dt>{t("pruefsaetze.urheber")}</dt>
          <dd>{zahl(d.creators)}</dd>
        </div>
        <div>
          <dt>{t("pruefsaetze.laeufe")}</dt>
          <dd>{zahl(d.runs)}</dd>
        </div>
      </dl>
      <Stichprobe pruefsatz={d} />
      <div className="pruefsatz-raster">
        <section className="tafel" aria-labelledby="datenblatt-titel">
          <h2 id="datenblatt-titel">{t("pruefsaetze.datenblatt")}</h2>
          {!blatt ? (
            <LeerZustand titel={t("pruefsaetze.ohneDatenblatt")} text={t("pruefsaetze.ohneDatenblattText")} />
          ) : datenblatt.isPending ? (
            <Skelett zeilen={8} hoehe={18} />
          ) : datenblatt.isError ? (
            <FehlerZustand fehler={datenblatt.error} erneut={() => void datenblatt.refetch()} />
          ) : (
            <Markdown text={datenblatt.data.text} pfad={datenblatt.data.path} ohneTitel />
          )}
        </section>
        <div className="pruefsatz-seite">
          <section className="tafel" aria-labelledby="lizenzen-titel">
            <h2 id="lizenzen-titel">{t("pruefsaetze.lizenzen")}</h2>
            <Verteilung werte={d.licenses} beschriftung={t("pruefsaetze.lizenzen")} />
          </section>
          <section className="tafel" aria-labelledby="quellen-titel">
            <h2 id="quellen-titel">{t("pruefsaetze.quellen")}</h2>
            <Verteilung werte={d.sources} beschriftung={t("pruefsaetze.quellen")} />
          </section>
          <section className="tafel" aria-labelledby="satzlaeufe-titel">
            <h2 id="satzlaeufe-titel">{t("pruefsaetze.letzteLaeufe")}</h2>
            {eigene.length === 0 ? (
              <p className="leise">{t("pruefsaetze.keineLaeufe")}</p>
            ) : (
              <ul className="kurzlaeufe">
                {eigene.map((l) => (
                  <li key={l.id}>
                    <Link to={`/qualitaet/laeufe/${l.id}`}>{ablaufName(t, l.workflow)}</Link>
                    <span className="leise">{datumZeit(l.created_at)}</span>
                    <Pruefartabzeichen check={l.check} />
                    {l.status === "SUCCEEDED" ? <Leitwert lauf={l} /> : <Statusabzeichen lauf={l} />}
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}

export function DokumentAnsicht() {
  const [parameter] = useSearchParams();
  const pfad = parameter.get("pfad") ?? "";
  const { t } = useSprache();
  const abfrage = useQuery({
    queryKey: ["qualitaet", "dokument", pfad],
    queryFn: () => api<Dokument>(`/api/v1/quality/documents?path=${encodeURIComponent(pfad)}`),
    enabled: Boolean(pfad),
  });
  useBrotkrumen([{ text: t("qualitaet.dokument") }, { text: abfrage.data?.title ?? "" }]);
  if (!pfad) return <LeerZustand titel={t("qualitaet.dokumentFehlt")} />;
  if (abfrage.isPending) return <Skelett zeilen={10} hoehe={18} />;
  if (abfrage.isError) return <FehlerZustand fehler={abfrage.error} erneut={() => void abfrage.refetch()} />;
  return (
    <article className="dokument-ansicht">
      <div className="seite-kopf">
        <div>
          <p className="seite-oberzeile">
            <code>{abfrage.data.path}</code>
          </p>
          <h1>{abfrage.data.title}</h1>
        </div>
      </div>
      <div className="tafel">
        <Markdown text={abfrage.data.text} pfad={abfrage.data.path} ohneTitel />
      </div>
    </article>
  );
}
