import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, ExternalLink, FileText, PencilLine, RefreshCw } from "lucide-react";
import { Fragment, useId, useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import { Abzeichen, Auswahl, Knopf, Meldung, Textbereich } from "../components/Grundbausteine";
import { Dialog } from "../components/Struktur";
import { FehlerZustand, LeerZustand, Skelett } from "../components/Zustaende";
import { uebersetzt } from "../foto/Ergebnisse";
import { Artpaar } from "../components/Artname";
import { useSprache, type Sprache } from "../i18n";
import type { AufgeloesterBeleg, Belegeintrag, Beschreibung, BeschreibungDetail, Beschreibungen, Satz } from "./typen";

/* Marken an das Satzende, damit die Prüfung sie dem Satz zuordnet. */
export function alsBearbeitungstext(saetze: Satz[]): string {
  return saetze
    .filter((s) => s.status !== "entfernt")
    .map((s) => {
      if (!s.belege.length) return s.text;
      const marken = ` [${s.belege.join(", ")}]`;
      return /[.!?]$/.test(s.text) ? s.text.replace(/([.!?])$/, `${marken}$1`) : `${s.text}${marken}`;
    })
    .join(" ");
}

/* Wissenschaftliche Namen aus den Belegen stehen kursiv, auch im Fließtext des Modells. */
export function mitNamen(text: string, namen: string[]): ReactNode {
  const bekannt = [...new Set(namen)].filter(Boolean).sort((a, b) => b.length - a.length);
  if (!bekannt.length) return text;
  const muster = new RegExp(`(${bekannt.map((n) => n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "g");
  return text.split(muster).map((teil, i) =>
    i % 2 === 1 ? (
      <i key={i} className="art">
        {teil}
      </i>
    ) : (
      teil
    ),
  );
}

/* Das letzte Wort bleibt mit den Marken in einer Zeile, damit keine Marke allein am Zeilenanfang steht. */
function satzTeile(text: string): [string, string] {
  const stelle = text.trimEnd().lastIndexOf(" ");
  return stelle < 0 ? ["", text] : [text.slice(0, stelle + 1), text.slice(stelle + 1)];
}

function BelegAnsicht({
  beschreibungId,
  marke,
  schliessen,
  sprache,
}: {
  beschreibungId: string;
  marke: string | null;
  schliessen: () => void;
  sprache: Sprache;
}) {
  const { t, datumZeit } = useSprache();
  const beleg = useQuery({
    queryKey: ["beschreibung", beschreibungId, "beleg", marke],
    queryFn: () => api<AufgeloesterBeleg>(`/api/v1/summaries/${beschreibungId}/evidence/${marke ?? ""}`),
    enabled: Boolean(marke),
  });
  const d = beleg.data;
  return (
    <Dialog
      offen={Boolean(marke)}
      schliessen={schliessen}
      titel={t("beschreibung.belegTitel", { marke: marke ?? "" })}
      fuss={
        <Knopf art="zweit" onClick={schliessen}>
          {t("aktion.schliessen")}
        </Knopf>
      }
    >
      {beleg.isPending ? (
        <Skelett zeilen={4} hoehe={18} />
      ) : beleg.isError ? (
        <FehlerZustand fehler={beleg.error} erneut={() => void beleg.refetch()} />
      ) : d ? (
        <div className="beleg-aufgeloest">
          <p className="beleg-satz">
            <span className="belegmarke-fest">{d.marker}</span> {d.text[sprache]}
          </p>
          <p className="reihe-eng">
            <Abzeichen>{uebersetzt(t, `belegeintrag.${d.kind}`, d.kind)}</Abzeichen>
            {d.suspicious && <Abzeichen art="warnung">{t("beschreibung.verdaechtig")}</Abzeichen>}
          </p>
          {d.photos.length > 0 && (
            <>
              <h3>{t("beschreibung.fotos", { anzahl: d.photos.length })}</h3>
              <ul className="beleg-fotos">
                {d.photos.map((f) => (
                  <li key={f.id}>
                    <Link to={`/fotos/${f.id}`}>
                      <img src={`/api/v1/photos/${f.id}/image/klein`} alt="" loading="lazy" />
                      <span>{f.file_name}</span>
                      {f.plot_code && <span className="beleg-flaeche">{f.plot_code}</span>}
                    </Link>
                  </li>
                ))}
              </ul>
            </>
          )}
          {d.plots.length > 0 && (
            <p>
              {t("beschreibung.probeflaechen")} {d.plots.map((p) => p.code).join(", ")}
            </p>
          )}
          {d.evidence.length > 0 && (
            <>
              <h3>{t("beschreibung.quellen")}</h3>
              <ul className="beleg-quellen">
                {d.evidence.map((e) => (
                  <li key={e.id}>
                    <div className="beleg-quelle-titel">{e.title}</div>
                    <div className="beleg-quelle-angaben">
                      {e.source}, {t("belege.abruf")} {datumZeit(e.retrieved_at)}
                      {e.license ? `, ${e.license}` : ""}
                    </div>
                    <p className="beleg-zitat">{e.citation}</p>
                    {e.url && (
                      <a href={e.url} target="_blank" rel="noreferrer noopener" className="beleg-adresse">
                        {t("belege.adresse")} <ExternalLink aria-hidden="true" />
                      </a>
                    )}
                  </li>
                ))}
              </ul>
            </>
          )}
          {!d.photos.length && !d.evidence.length && !d.plots.length && (
            <p className="ergebnis-fein">{t("beschreibung.belegStammdaten")}</p>
          )}
        </div>
      ) : null}
    </Dialog>
  );
}

/* Ein neuer Absatz beginnt, wenn der erste Beleg eines Satzes von anderer Art ist als zuvor. */
function absaetze(saetze: Satz[], artVon: (marke: string) => string | undefined): Satz[][] {
  const gruppen: Satz[][] = [];
  let vorher: string | undefined;
  for (const satz of saetze) {
    const art = satz.belege[0] ? artVon(satz.belege[0]) : vorher;
    const letzte = gruppen[gruppen.length - 1];
    if (!letzte || art !== vorher) gruppen.push([satz]);
    else letzte.push(satz);
    vorher = art;
  }
  return gruppen;
}

function Satzfolge({
  saetze,
  namen,
  artVon,
  hervor,
  setzeHervor,
  oeffnen,
  sprache,
}: {
  sprache: Sprache;
  saetze: Satz[];
  namen: string[];
  artVon: (marke: string) => string | undefined;
  hervor: string | null;
  setzeHervor: (marke: string | null) => void;
  oeffnen: (marke: string) => void;
}) {
  const { t } = useSprache();
  return absaetze(
    saetze.filter((s) => s.status !== "entfernt"),
    artVon,
  ).map((absatz, j) => (
    <p className="beschreibung-text" lang={sprache} key={j}>
      {absatz
        .map((s, i) => (
          <Fragment key={i}>
            <span
              className="beschreibung-satz"
              data-hervor={hervor && s.belege.includes(hervor) ? "" : undefined}
              data-status={s.status}
            >
              {mitNamen(satzTeile(s.text)[0], namen)}
              <span className="satz-ende">
              {mitNamen(satzTeile(s.text)[1], namen)}
              {s.belege.map((marke) => (
                <button
                  key={marke}
                  type="button"
                  className="belegmarke"
                  data-marke={marke}
                  data-aktiv={hervor === marke ? "" : undefined}
                  aria-label={t("beschreibung.belegOeffnen", { marke })}
                  onMouseEnter={() => setzeHervor(marke)}
                  onMouseLeave={() => setzeHervor(null)}
                  onFocus={() => setzeHervor(marke)}
                  onBlur={() => setzeHervor(null)}
                  onClick={() => oeffnen(marke)}
                >
                  {marke}
                </button>
              ))}
              </span>
              {s.status === "markiert" && (
                <span className="satz-unbelegt">
                  <Abzeichen art="warnung">{t("beschreibung.nichtBelegt")}</Abzeichen>
                </span>
              )}
            </span>{" "}
          </Fragment>
        ))}
    </p>
  ));
}

const QUELLEN = ["artbestimmung", "zaehlung", "foto", "probeflaeche", "beleg", "lebensraum", "erhebung"] as const;

function Belegliste({
  eintraege,
  namen,
  genutzt,
  hervor,
  setzeHervor,
  oeffnen,
}: {
  eintraege: Belegeintrag[];
  namen: Record<string, { de: string | null; en: string | null }>;
  genutzt: Set<string>;
  hervor: string | null;
  setzeHervor: (marke: string | null) => void;
  oeffnen: (marke: string) => void;
}) {
  const { t, sprache } = useSprache();
  const [alle, setzeAlle] = useState(false);
  // Statt den Satz zu wiederholen, nennt die Liste, woraus der Beleg stammt.
  const belegquelle = (e: Belegeintrag) => {
    const art = QUELLEN.find((q) => e.verweise[q]?.length);
    if (!art) return t(e.art === "erhebung" || e.art === "projekttext" ? "beschreibung.quelle.erhebung" : "beschreibung.quelle.stammdaten");
    if (art === "erhebung" || art === "lebensraum") return t(`beschreibung.quelle.${art}`);
    const anzahl = e.verweise[art]?.length ?? 0;
    return t(`beschreibung.quelle.${art}.${anzahl === 1 ? "eins" : "mehr"}`, { anzahl });
  };
  const sichtbar = alle ? eintraege : eintraege.filter((e) => genutzt.has(e.marke));
  return (
    <div className="belegspalte">
      <h3>{t("beschreibung.belege")}</h3>
      {/* Die Nummern stammen aus dem Paket. Ohne diesen Satz wirkt eine Lücke wie ein Fehler. */}
      {!alle && eintraege.length > genutzt.size && (
        <p className="ergebnis-fein">{t("beschreibung.nurZitierte", { anzahl: genutzt.size, gesamt: eintraege.length })}</p>
      )}
      <ol className="belegliste">
        {sichtbar.map((e) => (
          <li key={e.marke} data-hervor={hervor === e.marke ? "" : undefined} data-genutzt={genutzt.has(e.marke) ? "" : undefined}>
            <button
              type="button"
              className="beleg-eintrag"
              onMouseEnter={() => setzeHervor(e.marke)}
              onMouseLeave={() => setzeHervor(null)}
              onFocus={() => setzeHervor(e.marke)}
              onBlur={() => setzeHervor(null)}
              onClick={() => oeffnen(e.marke)}
            >
              <span className="belegmarke-fest">{e.marke}</span>
              <span className="beleg-eintrag-text">
                <span className="beleg-eintrag-art">
                  {uebersetzt(t, `belegeintrag.${e.art}`, e.art)}
                  {e.namen.length > 0 && (
                    <>
                      {" "}
                      {e.namen.map((n, i) => (
                        <Fragment key={n}>
                          {i > 0 && ", "}
                          <Artpaar wissenschaftlich={n} volksname={namen[n]?.[sprache]} />
                        </Fragment>
                      ))}
                    </>
                  )}
                </span>
                <span className="beleg-eintrag-quelle">{belegquelle(e)}</span>
              </span>
              {e.verdaechtig && <Abzeichen art="warnung">{t("beschreibung.verdaechtig")}</Abzeichen>}
            </button>
          </li>
        ))}
      </ol>
      {eintraege.length > genutzt.size && (
        <Knopf art="leise" groesse="klein" aria-expanded={alle} onClick={() => setzeAlle(!alle)}>
          {alle ? t("beschreibung.nurGenutzte") : t("beschreibung.alleBelege", { anzahl: eintraege.length })}
        </Knopf>
      )}
    </div>
  );
}

export function BeschreibungTafel({ erhebungId, darfVerwalten }: { erhebungId: string; darfVerwalten: boolean }) {
  const { t, sprache: oberflaeche, datumZeit } = useSprache();
  const client = useQueryClient();
  const [sprache, setzeSprache] = useState<Sprache>(oberflaeche);
  const [gewaehlt, setzeGewaehlt] = useState<string | null>(null);
  const [hervor, setzeHervor] = useState<string | null>(null);
  const [offeneMarke, setzeOffeneMarke] = useState<string | null>(null);
  const [entwurf, setzeEntwurf] = useState<string | null>(null);
  const [ansage, setzeAnsage] = useState("");
  const titelId = useId();

  const liste = useQuery({
    queryKey: ["erhebung", erhebungId, "beschreibungen", sprache],
    queryFn: () => api<Beschreibungen>(`/api/v1/surveys/${erhebungId}/summaries?language=${sprache}`),
    refetchInterval: (q) => (q.state.data?.open_job ? 1500 : false),
  });
  const versionen = liste.data?.summaries ?? [];
  const aktuelleId = gewaehlt && versionen.some((v) => v.id === gewaehlt) ? gewaehlt : (versionen[0]?.id ?? null);
  const detail = useQuery({
    queryKey: ["beschreibung", aktuelleId],
    queryFn: () => api<BeschreibungDetail>(`/api/v1/summaries/${aktuelleId ?? ""}`),
    enabled: Boolean(aktuelleId),
  });
  const offen = Boolean(liste.data?.open_job);
  // Endet ein Auftrag, springt die Ansicht auf die neue Version und sagt es an.
  const [warOffen, setzeWarOffen] = useState(offen);
  if (offen !== warOffen) {
    setzeWarOffen(offen);
    if (!offen) {
      setzeGewaehlt(null);
      setzeAnsage(t("beschreibung.erstellt"));
    }
  }

  const neuLaden = () => void client.invalidateQueries({ queryKey: ["erhebung", erhebungId, "beschreibungen"] });
  const anfordern = useMutation({
    mutationFn: () => api(`/api/v1/surveys/${erhebungId}/summaries`, { methode: "POST", body: { languages: ["de", "en"] } }),
    onSuccess: () => {
      setzeAnsage(t("beschreibung.wirdErstellt"));
      neuLaden();
    },
  });
  const speichern = useMutation({
    mutationFn: (text: string) => api<BeschreibungDetail>(`/api/v1/summaries/${aktuelleId ?? ""}`, { methode: "PUT", body: { text } }),
    onSuccess: (neu) => {
      setzeEntwurf(null);
      setzeGewaehlt(neu.id);
      setzeAnsage(t("beschreibung.gespeichert", { version: neu.version }));
      client.setQueryData(["beschreibung", neu.id], neu);
      neuLaden();
    },
  });
  const freigeben = useMutation({
    mutationFn: () => api<BeschreibungDetail>(`/api/v1/summaries/${aktuelleId ?? ""}/release`, { methode: "POST" }),
    onSuccess: (neu) => {
      setzeAnsage(t("beschreibung.freigegeben", { version: neu.version }));
      client.setQueryData(["beschreibung", neu.id], neu);
      neuLaden();
    },
  });

  const d = detail.data;
  const eintraege = useMemo(() => d?.evidence_package.eintraege ?? [], [d]);
  const namen = useMemo(() => eintraege.flatMap((e) => e.namen), [eintraege]);
  const artJeMarke = useMemo(() => new Map(eintraege.map((e) => [e.marke, e.art])), [eintraege]);
  const genutzt = useMemo(() => new Set((d?.sentences ?? []).filter((s) => s.status !== "entfernt").flatMap((s) => s.belege)), [d]);
  const entfernt = (d?.sentences ?? []).filter((s) => s.status === "entfernt");
  const bericht = d?.check_report ?? {};

  const kopf = (
    <div className="beschreibung-kopf">
      <div>
        <h2 id={titelId}>{t("auswertung.beschreibung")}</h2>
        {d && (
          <p className="reihe-eng">
            <Abzeichen art={d.status === "RELEASED" ? "erfolg" : "warnung"} symbol={d.status === "RELEASED" ? <CheckCircle2 aria-hidden="true" /> : undefined}>
              {d.status === "RELEASED" ? t("beschreibung.freigabeStatus") : t("beschreibung.entwurf")}
            </Abzeichen>
            <Abzeichen art="automatisch">{d.label}</Abzeichen>
          </p>
        )}
      </div>
      <div className="beschreibung-wahl">
        <Auswahl
          beschriftung={t("beschreibung.sprache")}
          value={sprache}
          onChange={(e) => {
            setzeSprache(e.target.value as Sprache);
            setzeGewaehlt(null);
            setzeEntwurf(null);
          }}
          optionen={[
            { wert: "de", text: t("sprache.de") },
            { wert: "en", text: t("sprache.en") },
          ]}
        />
        {versionen.length > 0 && (
          <Auswahl
            beschriftung={t("beschreibung.version")}
            value={aktuelleId ?? ""}
            onChange={(e) => {
              setzeGewaehlt(e.target.value);
              setzeEntwurf(null);
            }}
            optionen={versionen.map((v: Beschreibung) => ({
              wert: v.id,
              text: t("beschreibung.versionText", {
                version: v.version,
                status: v.status === "RELEASED" ? t("beschreibung.freigabeStatus") : t("beschreibung.entwurf"),
                zeit: datumZeit(v.created_at),
              }),
            }))}
          />
        )}
      </div>
    </div>
  );

  const gescheitert = !offen && liste.data?.failed_job;
  const fehlschlag = gescheitert ? (
    <Meldung
      art="warnung"
      titel={t("beschreibung.fehlgeschlagen")}
      aktion={
        darfVerwalten ? (
          <Knopf groesse="klein" laedt={anfordern.isPending} onClick={() => anfordern.mutate()}>
            {t("beschreibung.erneut")}
          </Knopf>
        ) : undefined
      }
    >
      {t("beschreibung.fehlgeschlagenText", {
        grund: uebersetzt(t, `fehlerklasse.${gescheitert.error_class ?? "intern"}`, gescheitert.error_class ?? ""),
      })}
    </Meldung>
  ) : null;

  let inhalt;
  if (liste.isPending) {
    inhalt = <Skelett zeilen={5} hoehe={20} />;
  } else if (liste.isError) {
    inhalt = <FehlerZustand fehler={liste.error} erneut={() => void liste.refetch()} />;
  } else if (!versionen.length && !offen) {
    inhalt = gescheitert ? (
      fehlschlag
    ) : (
      <LeerZustand
        symbol={<FileText aria-hidden="true" />}
        titel={t("beschreibung.keine")}
        text={t("beschreibung.keineText")}
        aktion={
          darfVerwalten ? (
            <Knopf art="haupt" laedt={anfordern.isPending} onClick={() => anfordern.mutate()}>
              {t("beschreibung.erzeugen")}
            </Knopf>
          ) : undefined
        }
      />
    );
  } else if (offen && !d) {
    inhalt = (
      <div className="beschreibung-wartet" aria-busy="true">
        <Meldung art="hinweis" titel={t("beschreibung.wirdErstellt")}>
          {t("beschreibung.wirdErstelltText")}
        </Meldung>
        <Skelett zeilen={4} hoehe={20} />
      </div>
    );
  } else if (detail.isPending) {
    inhalt = <Skelett zeilen={5} hoehe={20} />;
  } else if (detail.isError || !d) {
    inhalt = <FehlerZustand fehler={detail.error} erneut={() => void detail.refetch()} />;
  } else {
    inhalt = (
      <>
        {offen && (
          <Meldung art="hinweis" titel={t("beschreibung.wirdErstellt")}>
            {t("beschreibung.neueVersionText")}
          </Meldung>
        )}
        {fehlschlag}
        <div className="beschreibung-raster">
          <div className="beschreibung-haupt">
            {entwurf !== null ? (
              <form
                className="beschreibung-bearbeiten"
                onSubmit={(e) => {
                  e.preventDefault();
                  speichern.mutate(entwurf);
                }}
              >
                <Textbereich
                  beschriftung={t("beschreibung.text")}
                  hilfe={t("beschreibung.textHilfe")}
                  rows={10}
                  value={entwurf}
                  onChange={(e) => setzeEntwurf(e.target.value)}
                  fehler={speichern.isError ? t("beschreibung.speichernFehler") : undefined}
                />
                <div className="reihe-eng">
                  <Knopf art="haupt" type="submit" laedt={speichern.isPending} disabled={!entwurf.trim()}>
                    {t("beschreibung.speichern")}
                  </Knopf>
                  <Knopf art="leise" onClick={() => setzeEntwurf(null)}>
                    {t("aktion.abbrechen")}
                  </Knopf>
                </div>
              </form>
            ) : d.sentences.some((s) => s.status !== "entfernt") ? (
              <Satzfolge saetze={d.sentences} namen={namen} artVon={(marke) => artJeMarke.get(marke)} hervor={hervor} setzeHervor={setzeHervor} oeffnen={setzeOffeneMarke} sprache={sprache} />
            ) : (
              <p className="beschreibung-text" lang={sprache}>
                {d.body}
              </p>
            )}
            <p className="beschreibung-pruefung">
              {t("beschreibung.pruefung", {
                belegt: bericht.belegt ?? 0,
                saetze: bericht.saetze ?? d.sentences.length,
                markiert: bericht.markiert ?? 0,
                entfernt: bericht.entfernt ?? 0,
              })}{" "}
              {t("beschreibung.modell", { modell: d.model, prompt: d.prompt_version })}
            </p>
            {entfernt.length > 0 && (
              <details className="beschreibung-entfernt">
                <summary>{t("beschreibung.entfernteSaetze", { anzahl: entfernt.length })}</summary>
                <ul>
                  {entfernt.map((s, i) => (
                    <li key={i}>
                      <span className="entfernt-text">{s.text}</span>
                      <span className="entfernt-befunde">
                        {s.befunde.map((b) => uebersetzt(t, `befund.${b}`, b)).join(", ")}
                      </span>
                    </li>
                  ))}
                </ul>
              </details>
            )}
            {darfVerwalten && entwurf === null && (
              <div className="beschreibung-aktionen">
                <Knopf symbol={<PencilLine aria-hidden="true" />} onClick={() => setzeEntwurf(alsBearbeitungstext(d.sentences))}>
                  {t("beschreibung.bearbeiten")}
                </Knopf>
                <Knopf symbol={<RefreshCw aria-hidden="true" />} laedt={anfordern.isPending} disabled={offen} onClick={() => anfordern.mutate()}>
                  {t("beschreibung.neuErzeugen")}
                </Knopf>
                {d.status !== "RELEASED" && (
                  <Knopf art="haupt" symbol={<CheckCircle2 aria-hidden="true" />} laedt={freigeben.isPending} onClick={() => freigeben.mutate()}>
                    {t("beschreibung.freigeben")}
                  </Knopf>
                )}
              </div>
            )}
          </div>
          <Belegliste eintraege={eintraege} namen={d?.taxon_names ?? {}} genutzt={genutzt} hervor={hervor} setzeHervor={setzeHervor} oeffnen={setzeOffeneMarke} />
        </div>
        {aktuelleId && (
          <BelegAnsicht beschreibungId={aktuelleId} marke={offeneMarke} schliessen={() => setzeOffeneMarke(null)} sprache={sprache} />
        )}
      </>
    );
  }

  return (
    <section id="beschreibung" className="tafel auswertung-beschreibung" aria-labelledby={titelId}>
      {kopf}
      {inhalt}
      <p className="nur-vorleser" role="status" aria-live="polite">
        {ansage}
      </p>
    </section>
  );
}
