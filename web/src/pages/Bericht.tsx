import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Printer } from "lucide-react";
import { useMemo } from "react";
import { Link, useParams } from "react-router";
import { api } from "../api/client";
import { useInstanz } from "../api/sitzung";
import { stellenFuer, type Artenliste, type Artzeile, type BeschreibungDetail, type Beschreibungen, type Dichteschaetzung, type Zusammensetzung } from "../auswertung/typen";
import { Knopf } from "../components/Grundbausteine";
import { FehlerZustand, Skelett } from "../components/Zustaende";
import { text } from "../foto/Ergebnisse";
import { useSprache, type Schluessel } from "../i18n";
import type { Erhebung } from "./Projekt";
import type { Projekt } from "./Projekte";
import { volksname } from "../i18n/artnamen";

/* Freigegebene Fassung vor dem neuesten Entwurf. */
function berichtsfassung(liste: Beschreibungen | undefined): string | null {
  const versionen = liste?.summaries ?? [];
  return (versionen.find((v) => v.status === "RELEASED") ?? versionen[0])?.id ?? null;
}

function Artentabelle({ zeilen, vorschlag }: { zeilen: Artzeile[]; vorschlag: boolean }) {
  const { t, sprache, zahl, prozent } = useSprache();
  return (
    <table className="bericht-tabelle">
      <thead>
        <tr>
          <th scope="col">{t("arten.taxon")}</th>
          <th scope="col">{t("arten.familie")}</th>
          <th scope="col" data-zahl="">{t("arten.fotos")}</th>
          <th scope="col" data-zahl="">{t("arten.probeflaechen")}</th>
          {vorschlag && <th scope="col" data-zahl="">{t("arten.hoechste")}</th>}
          <th scope="col">{t("arten.fundmeldungen")}</th>
          <th scope="col">{t("arten.gefaehrdung")}</th>
        </tr>
      </thead>
      <tbody>
        {zeilen.map((z) => {
          const name = volksname(z, sprache);
          return (
            <tr key={z.taxon_id}>
              <td>
                <span className="art">{z.canonical_name}</span>
                {name ? ` (${name})` : ""}
              </td>
              <td>{z.family ?? ""}</td>
              <td data-zahl="">{zahl(z.photos)}</td>
              <td data-zahl="">{zahl(z.plots)}</td>
              {vorschlag && <td data-zahl="">{z.best_probability !== null ? prozent(z.best_probability) : ""}</td>}
              <td>{z.occurrences ? t("arten.fundmeldungenText", { anzahl: zahl(z.occurrences.count), km: zahl(z.occurrences.radius_km) }) : t("arten.keineAngabe")}</td>
              <td>{z.threat ? t("arten.gefaehrdungText", { code: z.threat.code }) : t("arten.keineAngabe")}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

export function Bericht() {
  const { erhebungId = "" } = useParams();
  const { t, sprache, zahl, prozent, datum, datumZeit } = useSprache();
  const instanz = useInstanz();
  const erhebung = useQuery({ queryKey: ["erhebung", erhebungId], queryFn: () => api<Erhebung>(`/api/v1/surveys/${erhebungId}`) });
  const projektId = erhebung.data?.project_id ?? "";
  const projekt = useQuery({ queryKey: ["projekt", projektId], queryFn: () => api<Projekt>(`/api/v1/projects/${projektId}`), enabled: Boolean(projektId) });
  const arten = useQuery({ queryKey: ["erhebung", erhebungId, "arten"], queryFn: () => api<Artenliste>(`/api/v1/surveys/${erhebungId}/species`) });
  const dichte = useQuery({
    queryKey: ["erhebung", erhebungId, "dichte", "blueten/bluete"],
    queryFn: () => api<Dichteschaetzung>(`/api/v1/surveys/${erhebungId}/density?object_set=blueten&group=bluete`),
  });
  const zusammensetzung = useQuery({ queryKey: ["erhebung", erhebungId, "zusammensetzung"], queryFn: () => api<Zusammensetzung>(`/api/v1/surveys/${erhebungId}/composition`) });
  const liste = useQuery({
    queryKey: ["erhebung", erhebungId, "beschreibungen", sprache],
    queryFn: () => api<Beschreibungen>(`/api/v1/surveys/${erhebungId}/summaries?language=${sprache}`),
  });
  const fassungId = berichtsfassung(liste.data);
  const fassung = useQuery({
    queryKey: ["beschreibung", fassungId],
    queryFn: () => api<BeschreibungDetail>(`/api/v1/summaries/${fassungId ?? ""}`),
    enabled: Boolean(fassungId),
  });
  const stand = useMemo(() => new Date().toISOString(), []);
  const alle = [erhebung, arten, dichte, zusammensetzung, liste];
  if (alle.some((a) => a.isPending) || (fassungId && fassung.isPending)) {
    return (
      <main className="bericht" aria-busy="true">
        <Skelett zeilen={8} hoehe={20} />
      </main>
    );
  }
  const fehler = alle.find((a) => a.isError);
  if (fehler || !erhebung.data) {
    return (
      <main className="bericht">
        <FehlerZustand fehler={fehler?.error} erneut={() => alle.forEach((a) => void a.refetch())} />
      </main>
    );
  }
  const e = erhebung.data;
  const b = fassung.data;
  const genutzt = new Set((b?.sentences ?? []).filter((s) => s.status !== "entfernt").flatMap((s) => s.belege));
  const belege = (b?.evidence_package.eintraege ?? []).filter((x) => genutzt.has(x.marke));
  const d = dichte.data?.density;
  const z = zusammensetzung.data;
  const klassenname = (key: string) => {
    const k = z?.classes.find((c) => c.key === key);
    return k ? (k.kind === "taxon" ? (k.scientific_name ?? text(k.label, sprache)) : text(k.label, sprache)) : key;
  };
  return (
    <main className="bericht">
      <div className="bericht-werkzeuge">
        <Link className="knopf" data-art="leise" to={`/erhebungen/${erhebungId}/auswertung`}>
          <ArrowLeft aria-hidden="true" />
          {t("bericht.zurueck")}
        </Link>
        <Knopf art="haupt" symbol={<Printer aria-hidden="true" />} onClick={() => window.print()}>
          {t("bericht.drucken")}
        </Knopf>
      </div>
      <article className="bericht-blatt">
        <header className="bericht-kopf">
          <p className="bericht-instanz">{instanz.data?.instance_name ?? ""}</p>
          <h1>{t("bericht.titel", { name: e.name })}</h1>
          <p className="bericht-angaben">
            {projekt.data?.name ? `${projekt.data.name} · ` : ""}
            {t(`methode.${e.method}` as Schluessel)} · {t(`plan.${e.sampling_design}` as Schluessel)}
            {e.start_date ? ` · ${e.end_date ? t("allgemein.zeitraum", { von: datum(e.start_date), bis: datum(e.end_date) }) : datum(e.start_date)}` : ""}
          </p>
          <p className="bericht-angaben">{t("bericht.stand", { zeit: datumZeit(stand) })}</p>
        </header>

        <section className="bericht-abschnitt">
          <h2>{t("auswertung.kennzahlen")}</h2>
          <dl className="bericht-kennzahlen">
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
              <dd>{zahl(arten.data?.confirmed.length ?? 0)}</dd>
            </div>
            <div>
              <dt>{t("auswertung.vorgeschlageneTaxa")}</dt>
              <dd>{zahl(arten.data?.proposed.length ?? 0)}</dd>
            </div>
          </dl>
        </section>

        <section className="bericht-abschnitt">
          <h2>{t("auswertung.beschreibung")}</h2>
          {b ? (
            <>
              <p className="bericht-hinweis">
                {b.label} {b.status === "RELEASED" ? t("bericht.freigegeben", { version: b.version, zeit: b.released_at ? datum(b.released_at) : "" }) : t("bericht.entwurf", { version: b.version })}
              </p>
              <p className="bericht-text" lang={b.language}>
                {b.sentences.length
                  ? b.sentences
                      .filter((s) => s.status !== "entfernt")
                      .map((s) => `${s.text}${s.belege.length ? ` [${s.belege.join(", ")}]` : ""}${s.status === "markiert" ? ` (${t("beschreibung.nichtBelegt")})` : ""}`)
                      .join(" ")
                  : b.body}
              </p>
              {belege.length > 0 && (
                <ol className="bericht-belege" lang={b.language}>
                  {belege.map((x) => (
                    <li key={x.marke}>
                      <span className="bericht-marke">{x.marke}</span> {b.language === "de" ? x.de : x.en}
                    </li>
                  ))}
                </ol>
              )}
            </>
          ) : (
            <p>{t("beschreibung.keine")}</p>
          )}
        </section>

        <section className="bericht-abschnitt">
          <h2>{t("auswertung.arten")}</h2>
          <h3>{t("arten.bestaetigt")}</h3>
          {arten.data?.confirmed.length ? <Artentabelle zeilen={arten.data.confirmed} vorschlag={false} /> : <p>{t("arten.keineBestaetigt")}</p>}
          <h3>{t("arten.vorgeschlagen")}</h3>
          <p className="bericht-hinweis">{t("arten.vorgeschlagenText")}</p>
          {arten.data?.proposed.length ? <Artentabelle zeilen={arten.data.proposed} vorschlag /> : <p>{t("arten.keineVorgeschlagen")}</p>}
          <p className="bericht-hinweis">{t("arten.kontextQuelle")}</p>
        </section>

        <section className="bericht-abschnitt">
          <h2>{t("auswertung.dichte")}</h2>
          {d && dichte.data ? (
            <>
              <p>
                {t("bericht.dichte", {
                  objekt: text(dichte.data.label, sprache),
                  wert: zahl(d.mean, stellenFuer(d.mean)),
                  unten: zahl(d.lower, stellenFuer(d.lower)),
                  oben: zahl(d.upper, stellenFuer(d.upper)),
                  niveau: prozent(d.level),
                  flaechen: zahl(dichte.data.n_plots),
                })}
              </p>
              <table className="bericht-tabelle">
                <thead>
                  <tr>
                    <th scope="col">{t("dichte.probeflaeche")}</th>
                    <th scope="col" data-zahl="">{t("dichte.flaeche")}</th>
                    <th scope="col" data-zahl="">{t("dichte.anzahl")}</th>
                    <th scope="col" data-zahl="">{t("dichte.einheit", { objekt: text(dichte.data.label, sprache) })}</th>
                    <th scope="col" data-zahl="">{t("dichte.unten")}</th>
                    <th scope="col" data-zahl="">{t("dichte.oben")}</th>
                  </tr>
                </thead>
                <tbody>
                  {dichte.data.plots.map((p) => (
                    <tr key={p.plot_id}>
                      <td>{p.code}</td>
                      <td data-zahl="">{zahl(p.area_m2, 1)}</td>
                      <td data-zahl="">{zahl(p.count, 1)}</td>
                      <td data-zahl="">{zahl(p.density, stellenFuer(p.density))}</td>
                      <td data-zahl="">{p.lower !== null ? zahl(p.lower, stellenFuer(p.lower)) : ""}</td>
                      <td data-zahl="">{p.upper !== null ? zahl(p.upper, stellenFuer(p.upper)) : ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <h3>{t("bericht.annahmen")}</h3>
              <ol className="bericht-annahmen" lang={sprache}>
                {dichte.data.assumptions.map((a, i) => (
                  <li key={i}>{sprache === "de" ? a.de : a.en}</li>
                ))}
              </ol>
            </>
          ) : (
            <p>{t("dichte.keineText")}</p>
          )}
        </section>

        <section className="bericht-abschnitt">
          <h2>{t("auswertung.zusammensetzung")}</h2>
          {z && z.plots.some((p) => Object.keys(p.shares).length) ? (
            <>
              <p className="bericht-hinweis">{text(z.share_note, sprache)}</p>
              <table className="bericht-tabelle">
                <thead>
                  <tr>
                    <th scope="col">{t("dichte.probeflaeche")}</th>
                    {z.classes.map((k) => (
                      <th key={k.key} scope="col" data-zahl="">
                        {klassenname(k.key)}
                      </th>
                    ))}
                    <th scope="col" data-zahl="">{t("kennzahl.shannon")}</th>
                  </tr>
                </thead>
                <tbody>
                  {z.plots.map((p) => (
                    <tr key={p.plot_id}>
                      <td>{p.code}</td>
                      {z.classes.map((k) => (
                        <td key={k.key} data-zahl="">
                          {prozent(p.shares[k.key] ?? 0)}
                        </td>
                      ))}
                      <td data-zahl="">{p.indices.shannon === null ? "" : zahl(p.indices.shannon, 2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="bericht-hinweis">{text(z.index_note, sprache)}</p>
            </>
          ) : (
            <p>{t("zusammensetzung.keineText")}</p>
          )}
        </section>
        <footer className="bericht-fuss">{t("bericht.fuss")}</footer>
      </article>
    </main>
  );
}
