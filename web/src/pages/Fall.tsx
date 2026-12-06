import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Keyboard, Search, X } from "lucide-react";
import { Fragment, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { api } from "../api/client";
import { useSitzung } from "../api/sitzung";
import {
  gruppeVon,
  istUnsicher,
  merkeBegutachtet,
  type Fall,
  type Markierungsklasse,
  type Pruefung,
  type TaxonTreffer,
} from "../begutachtung/typen";
import { Ebenenwahl, KLEINER_WERT, kleineDerMenge, type Ebene } from "../components/Daten";
import { Abzeichen, Auswahl, Knopf, Meldung, Textbereich, Textfeld } from "../components/Grundbausteine";
import { Reiter } from "../components/Struktur";
import { FehlerZustand, fehlerText, LeerZustand, Skelett } from "../components/Zustaende";
import { Bildbetrachter, type AuswahlTexte, type Vergleich } from "../foto/Bildbetrachter";
import { Clusterbenennung, useClustername, useDeckungsklassen } from "../foto/Clusterbenennung";
import { Abfragegebiet, uebersetzt } from "../foto/Ergebnisse";
import { markierungsSchichten, RAHMEN_EBENEN, START_EBENEN, strukturSchichten, type Ebenenstand } from "../foto/schichten";
import type { ArtErgebnis, ArtKandidat, FotoDaten, Markierung, Region, Struktur } from "../foto/typen";
import { useSprache, type Schluessel } from "../i18n";
import { useBrotkrumen } from "../shell/Pfad";
import { fallPfad, Gruende, usePruefliste } from "./Begutachtung";
import { volksname } from "../i18n/artnamen";
import { grundTexte } from "../begutachtung/Gruende";

/*
 * Arbeitsansicht der Begutachtung. Links das Foto mit Markierungen, rechts Art, Markierungen,
 * Cluster und Aufnahmeart. Alles geht mit Maus und Tastatur. Nach jeder Entscheidung zur Art
 * öffnet sich der nächste Fall der Prüfliste mit denselben Filtern. Mit Vier-Augen-Prüfung
 * öffnet ein Verweis aus der Prüfliste die Zweitprüfung einer fremden Entscheidung.
 */

const REITER = ["art", "markierungen", "cluster", "aufnahmeart"] as const;
type ReiterId = (typeof REITER)[number];
const AUFNAHMEARTEN = ["CLOSEUP", "TOPDOWN", "OBLIQUE", "LANDSCAPE", "AERIAL"] as const;

type Wahl =
  | { art: "kandidat"; kandidat: ArtKandidat }
  | { art: "rang"; rang: "GENUS" | "FAMILY"; name: string }
  | { art: "anderes"; treffer: TaxonTreffer };

type Rahmenmodus = { art: "neu"; klasse: string } | { art: "verschieben"; id: string } | null;

function wahlSchluessel(wahl: Wahl | null): string {
  if (!wahl) return "";
  if (wahl.art === "kandidat") return `k:${wahl.kandidat.taxon_key}`;
  if (wahl.art === "rang") return `r:${wahl.rang}`;
  return `a:${wahl.treffer.id ?? wahl.treffer.gbif_key}`;
}

/*
 * Tasten der Arbeitsansicht gelten überall auf der Seite, auch nach dem Wechsel zum nächsten Fall,
 * aber nicht in Eingabefeldern, im Bildbetrachter und in Dialogen.
 */
function tasteGilt(ereignis: globalThis.KeyboardEvent): boolean {
  if (ereignis.altKey || ereignis.ctrlKey || ereignis.metaKey || ereignis.defaultPrevented) return false;
  const ziel = ereignis.target as HTMLElement | null;
  if (ziel?.closest?.("input:not([type=radio]), textarea, select, .bildbetrachter, [role=dialog]")) return false;
  return true;
}

function useFalldaten(fotoId: string) {
  const foto = useQuery({ queryKey: ["foto", fotoId], queryFn: () => api<FotoDaten>(`/api/v1/photos/${fotoId}`) });
  const arten = useQuery({
    queryKey: ["foto", fotoId, "arten"],
    queryFn: () => api<ArtErgebnis[]>(`/api/v1/photos/${fotoId}/species`),
  });
  const markierungen = useQuery({
    queryKey: ["foto", fotoId, "markierungen"],
    queryFn: () => api<Markierung[]>(`/api/v1/photos/${fotoId}/detections`),
  });
  const struktur = useQuery({
    queryKey: ["foto", fotoId, "struktur"],
    queryFn: () => api<Struktur[]>(`/api/v1/photos/${fotoId}/structure`),
  });
  const pruefungen = useQuery({
    queryKey: ["foto", fotoId, "pruefungen"],
    queryFn: () => api<Pruefung[]>(`/api/v1/photos/${fotoId}/reviews`),
  });
  return { foto, arten, markierungen, struktur, pruefungen };
}

/* --- Art ------------------------------------------------------------------------------------ */

function Taxonsuche({ waehle, feld }: { waehle: (treffer: TaxonTreffer) => void; feld: React.RefObject<HTMLInputElement | null> }) {
  const { t, sprache } = useSprache();
  const [text, setzeText] = useState("");
  const [gbif, setzeGbif] = useState(false);
  const suche = text.trim();
  const treffer = useQuery({
    queryKey: ["taxa", suche, gbif],
    queryFn: () => api<TaxonTreffer[]>(`/api/v1/taxa?q=${encodeURIComponent(suche)}&limit=8${gbif ? "&gbif=true" : ""}`),
    enabled: suche.length >= 2,
  });
  return (
    <div className="taxonsuche">
      <Textfeld
        ref={feld}
        beschriftung={t("fall.taxonSuchen")}
        type="search"
        value={text}
        hilfe={t("fall.taxonHilfe")}
        onChange={(e) => {
          setzeText(e.target.value);
          setzeGbif(false);
        }}
      />
      {suche.length >= 2 && (
        <div className="taxon-treffer" aria-live="polite">
          {treffer.isPending ? (
            <Skelett zeilen={2} hoehe={20} />
          ) : treffer.isError ? (
            <FehlerZustand fehler={treffer.error} erneut={() => void treffer.refetch()} />
          ) : (
            <>
              <ul>
                {(treffer.data ?? []).map((h) => (
                  <li key={`${h.id}-${h.gbif_key}`}>
                    <button type="button" className="taxon-knopf" onClick={() => waehle(h)}>
                      <span className="art">{h.canonical_name}</span>
                      <span className="leise">
                        {volksname(h, sprache) ?? ""} {uebersetzt(t, `rang.${h.rank}`, h.rank)}
                        {h.source === "gbif" ? ` · ${t("fall.ausGbif")}` : ""}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
              {!treffer.data?.length && <p className="leise">{t("fall.keineTreffer")}</p>}
              {!gbif && (
                <Knopf art="leise" groesse="klein" symbol={<Search aria-hidden="true" />} onClick={() => setzeGbif(true)}>
                  {t("fall.beiGbif")}
                </Knopf>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}

function Entscheidung({
  ergebnis,
  wahl,
  setzeWahl,
  kommentar,
  setzeKommentar,
  kommentarFeld,
  suchfeld,
  entscheiden,
  verwerfen,
  laeuft,
  vierAugen,
}: {
  ergebnis: ArtErgebnis;
  wahl: Wahl | null;
  setzeWahl: (w: Wahl) => void;
  kommentar: string;
  setzeKommentar: (k: string) => void;
  kommentarFeld: React.RefObject<HTMLTextAreaElement | null>;
  suchfeld: React.RefObject<HTMLInputElement | null>;
  entscheiden: () => void;
  verwerfen: () => void;
  laeuft: "entscheiden" | "verwerfen" | null;
  vierAugen: boolean;
}) {
  const { t, prozent, sprache } = useSprache();
  const menge = new Set(ergebnis.prediction_set.map((k) => k.taxon_key));
  const gewaehlt = wahlSchluessel(wahl);
  // Alle Arten der Vorhersagemenge stehen zur Wahl, mindestens neun Kandidaten. Arten der Menge
  // unter 1 % stehen gesammelt in einer Zeile, bis jemand sie aufklappt oder eine davon gewählt ist.
  // Die Ziffern 1 bis 9 wählen die Arten auf den Rängen 1 bis 9. Die Ziffer ist der Rang und bleibt
  // beim Aufklappen gleich. Eine gesammelte Art öffnet die Sammelzeile, sobald ihre Ziffer sie wählt.
  const [offenFuer, setzeOffenFuer] = useState<string | null>(null);
  // Mindestens eine Art außerhalb der Menge bleibt sichtbar, damit das Ende der Menge zu sehen ist.
  const liste = ergebnis.candidates.slice(0, Math.max(9, menge.size + 1));
  const kleine = kleineDerMenge(liste, (k) => menge.has(k.taxon_key), (k) => k.probability);
  const klein =
    offenFuer === ergebnis.id || (wahl?.art === "kandidat" && kleine.some((k) => k.taxon_key === wahl.kandidat.taxon_key))
      ? []
      : kleine;
  const optionen: { schluessel: string; wahl: Wahl; inhalt: ReactNode; taste?: number }[] = liste
    .map((k, rang) => ({ k, rang }))
    .filter(({ k }) => !klein.includes(k))
    .map(({ k, rang }) => ({
      schluessel: `k:${k.taxon_key}`,
      wahl: { art: "kandidat", kandidat: k },
      taste: rang < 9 ? rang + 1 : undefined,
      inhalt: (
        <>
          <span className="wahl-name">
            <span className="art">{k.canonical_name}</span>
            {volksname(k, sprache) && <span className="leise"> {volksname(k, sprache)}</span>}
            {k.protected && <Abzeichen art="warnung">{t("grund.schutzhinweis")}</Abzeichen>}
          </span>
          <span className="wahl-wert">{prozent(k.probability)}</span>
          <span className="balken" aria-hidden="true">
            <span style={{ width: `${Math.max(k.probability * 100, 1)}%` }} />
          </span>
        </>
      ),
    }));
  if (ergebnis.higher_rank) {
    const rang = ergebnis.higher_rank.rank === "FAMILY" ? "FAMILY" : "GENUS";
    optionen.push({
      schluessel: `r:${rang}`,
      wahl: { art: "rang", rang, name: ergebnis.higher_rank.name },
      inhalt: (
        <>
          <span className="wahl-name">
            {t(`rang.${rang}` as Schluessel)} <span className="art">{ergebnis.higher_rank.name}</span>
          </span>
          <span className="wahl-wert">{prozent(ergebnis.higher_rank.probability)}</span>
        </>
      ),
    });
  }
  if (wahl?.art === "anderes") {
    optionen.push({
      schluessel: gewaehlt,
      wahl,
      inhalt: (
        <span className="wahl-name">
          {t("fall.anderes")} <span className="art">{wahl.treffer.canonical_name}</span>
        </span>
      ),
    });
  }
  const inMenge = (o: (typeof optionen)[number]) => o.wahl.art === "kandidat" && menge.has(o.wahl.kandidat.taxon_key);
  const letzteInMenge = optionen.map(inMenge).lastIndexOf(true);
  const artname = (schluessel: number) =>
    [...ergebnis.candidates, ...(ergebnis.without_prior?.candidates ?? [])].find((k) => k.taxon_key === schluessel)
      ?.canonical_name ?? String(schluessel);
  const erklaerteGruende = ergebnis.review_reasons.filter((g) => gruppeVon(g) !== "unsicher");
  const aktion =
    wahl?.art === "kandidat" && wahl.kandidat.taxon_key === ergebnis.top?.taxon_key
      ? t("fall.bestaetigen")
      : t("fall.uebernehmen");
  return (
    <div className="entscheidung">
      {/* Unsichere Gründe nennt schon das Abzeichen im Kopf. Der Kasten erklärt nur Hinweise, Schutz und
          Stichprobe, damit die Kandidaten auch bei 1280 px weit oben stehen. */}
      {erklaerteGruende.length > 0 && (
        <Meldung art="hinweis">
          {t("arten.grundSatz", {
            gruende: new Intl.ListFormat(sprache, { type: "conjunction" }).format(
              grundTexte(erklaerteGruende, ergebnis.hints, t, artname, (teile) => new Intl.ListFormat(sprache, { type: "conjunction" }).format(teile)),
            ),
          })}
        </Meldung>
      )}
      <fieldset className="wahl-liste" data-kalibriert={ergebnis.calibrated ? undefined : "nein"}>
        <legend>{t("fall.entscheidung")}</legend>
        {!ergebnis.calibrated && (
          <p className="kandidaten-kopf">
            <span className="kandidaten-muster" aria-hidden="true" />
            {t("wahrscheinlichkeit.modellwerte")}
          </p>
        )}
        {menge.size > 0 && (
          <p className="mengen-klammer">
            <span>
              {t(
                ergebnis.calibrated
                  ? menge.size === 1
                    ? "menge.eine"
                    : "menge.mehrere"
                  : menge.size === 1
                    ? "menge.eineRoh"
                    : "menge.mehrereRoh",
                { niveau: prozent(ergebnis.set_level), anzahl: menge.size },
              )}
              .
              {ergebnis.calibrated && menge.size > 1 && (
                <>
                  {" "}
                  {(ergebnis.top_probability ?? 0) >= ergebnis.set_level
                    ? t("menge.erklaertHoch", { erste: prozent(ergebnis.top_probability ?? 0) })
                    : t("menge.erklaert")}
                </>
              )}
            </span>
          </p>
        )}
        {optionen.map((o, i) => (
          <Fragment key={o.schluessel}>
            <label className="wahl" data-menge={inMenge(o) || undefined}>
              <input
                type="radio"
                name="entscheidung"
                value={o.schluessel}
                checked={gewaehlt === o.schluessel}
                onChange={() => setzeWahl(o.wahl)}
                data-taste={o.taste}
              />
              {o.taste ? <kbd aria-hidden="true">{o.taste}</kbd> : <span className="wahl-leer" aria-hidden="true" />}
              {o.inhalt}
            </label>
            {i === letzteInMenge && klein.length > 0 && (
              <button type="button" className="kandidat-sammel-knopf wahl-sammel" aria-expanded={false} onClick={() => setzeOffenFuer(ergebnis.id)}>
                {t("menge.sammel", {
                  anzahl: klein.length,
                  wert: prozent(KLEINER_WERT),
                  summe: prozent(klein.reduce((s, k) => s + k.probability, 0)),
                })}
              </button>
            )}
            {i === letzteInMenge && <p className="mengen-ende">{menge.size === 1 ? t("menge.ende.eins") : t("menge.ende", { anzahl: menge.size })}</p>}
          </Fragment>
        ))}
        <p className="mengen-satz">
          {ergebnis.set_sentence[sprache]} <Link to="/hilfe/unsicherheit">{t("arten.wasHeisstDas")}</Link>
        </p>
      </fieldset>
      <Taxonsuche feld={suchfeld} waehle={(treffer) => setzeWahl({ art: "anderes", treffer })} />
      <Textbereich
        ref={kommentarFeld}
        beschriftung={t("fall.kommentar")}
        rows={2}
        value={kommentar}
        maxLength={2000}
        onChange={(e) => setzeKommentar(e.target.value)}
      />
      {vierAugen && <Meldung art="hinweis">{t("fall.vierAugenHinweis")}</Meldung>}
      <div className="reihe entscheidung-leiste">
        <Knopf
          art="haupt"
          disabled={!wahl}
          laedt={laeuft === "entscheiden"}
          onClick={entscheiden}
          aria-keyshortcuts="a"
          aria-describedby={wahl ? undefined : "entscheidung-fehlt"}
        >
          {aktion}
          <kbd aria-hidden="true">A</kbd>
        </Knopf>
        <Knopf art="gefahr" laedt={laeuft === "verwerfen"} onClick={verwerfen} aria-keyshortcuts="x">
          {t("fall.verwerfen")}
          <kbd aria-hidden="true">X</kbd>
        </Knopf>
        {!wahl && (
          <p className="entscheidung-fehlt" id="entscheidung-fehlt">
            {t("fall.ersteWahl")}
          </p>
        )}
      </div>
    </div>
  );
}

function Zweitpruefung({
  pruefung,
  kommentar,
  setzeKommentar,
  kommentarFeld,
  antworten,
  laeuft,
}: {
  pruefung: Pruefung;
  kommentar: string;
  setzeKommentar: (k: string) => void;
  kommentarFeld: React.RefObject<HTMLTextAreaElement | null>;
  antworten: (zustimmung: boolean) => void;
  laeuft: boolean | null;
}) {
  const { t, datumZeit } = useSprache();
  const { konto } = useSitzung();
  const eigene = pruefung.reviewer_id === konto?.id;
  return (
    <div className="entscheidung">
      <div className="tafel erste-entscheidung">
        <h2>{t("fall.ersteEntscheidung")}</h2>
        <p>
          {t(`pruefung.aktion.${pruefung.action}` as Schluessel)}
          {pruefung.after.name && (
            <>
              {" "}
              <span className="art">{pruefung.after.name}</span>
            </>
          )}
        </p>
        <p className="leise">{datumZeit(pruefung.created_at)}</p>
        {pruefung.comment && <blockquote>{pruefung.comment}</blockquote>}
      </div>
      {eigene ? (
        <Meldung art="hinweis">{t("fall.eigeneEntscheidung")}</Meldung>
      ) : (
        <>
          <Textbereich
            ref={kommentarFeld}
            beschriftung={t("fall.kommentar")}
            rows={2}
            value={kommentar}
            maxLength={2000}
            onChange={(e) => setzeKommentar(e.target.value)}
          />
          <div className="reihe entscheidung-leiste">
            <Knopf art="haupt" laedt={laeuft === true} onClick={() => antworten(true)} aria-keyshortcuts="a">
              {t("fall.zustimmen")}
              <kbd aria-hidden="true">A</kbd>
            </Knopf>
            <Knopf art="gefahr" laedt={laeuft === false} onClick={() => antworten(false)} aria-keyshortcuts="x">
              {t("fall.ablehnen")}
              <kbd aria-hidden="true">X</kbd>
            </Knopf>
          </div>
        </>
      )}
    </div>
  );
}

function Verlauf({ pruefungen }: { pruefungen: Pruefung[] }) {
  const { t, datumZeit } = useSprache();
  if (!pruefungen.length) return null;
  return (
    <section className="ergebnis-abschnitt" aria-labelledby="fall-verlauf">
      <h2 id="fall-verlauf">{t("fall.verlauf")}</h2>
      <ol className="fall-verlauf">
        {[...pruefungen].reverse().map((p) => (
          <li key={p.id}>
            <span>
              {t(`pruefziel.${p.target}` as Schluessel)} · {t(`pruefung.aktion.${p.action}` as Schluessel)}
              {p.after.name ? (
                <>
                  {" "}
                  <span className="art">{p.after.name}</span>
                </>
              ) : null}
            </span>
            <Abzeichen art={p.status === "FINAL" ? "erfolg" : "hinweis"}>
              {p.status === "FINAL" ? t("fall.abgeschlossen") : t("pruefung.wartetAufZweite")}
            </Abzeichen>
            <span className="leise">{datumZeit(p.created_at)}</span>
            {p.comment && <span className="fall-kommentar">{p.comment}</span>}
          </li>
        ))}
      </ol>
    </section>
  );
}

/* --- Markierungen --------------------------------------------------------------------------- */

function Markierungen({
  markierungen,
  gewaehlt,
  waehle,
  klassen,
  modus,
  setzeModus,
  aendern,
  laeuft,
  kommentar,
  setzeKommentar,
}: {
  markierungen: Markierung[] | undefined;
  gewaehlt: string | null;
  waehle: (id: string) => void;
  klassen: Markierungsklasse[];
  modus: Rahmenmodus;
  setzeModus: (m: Rahmenmodus) => void;
  aendern: (id: string, status: "CONFIRMED" | "REJECTED") => void;
  laeuft: boolean;
  kommentar: string;
  setzeKommentar: (k: string) => void;
}) {
  const { t, prozent, sprache } = useSprache();
  const [klasse, setzeKlasse] = useState("");
  const liste = (markierungen ?? []).filter((m) => m.status !== "REJECTED");
  const verworfen = (markierungen ?? []).length - liste.length;
  const klassenwahl = klasse || (klassen[0] ? `${klassen[0].object_set}/${klassen[0].label}` : "");
  const auswahl = liste.find((m) => m.id === gewaehlt) ?? null;
  return (
    <div className="stapel">
      {markierungen === undefined ? (
        <Skelett zeilen={4} hoehe={24} />
      ) : liste.length === 0 ? (
        <LeerZustand titel={t("fall.keineMarkierungen")} text={t("fall.keineMarkierungenText")} />
      ) : (
        <fieldset className="wahl-liste marken-liste">
          <legend>
            {t("fall.markierungen", { anzahl: liste.length })}
            {verworfen > 0 && <span className="leise"> · {t("fall.verworfeneMarkierungen", { anzahl: verworfen })}</span>}
          </legend>
          {liste.map((m) => (
            <label key={m.id} className="wahl" data-schlicht>
              <input type="radio" name="markierung" checked={gewaehlt === m.id} onChange={() => waehle(m.id)} />
              <span className="wahl-name">
                {m.label_text[sprache]}
                {m.probability !== null && <span className="leise"> {prozent(m.probability)}</span>}
              </span>
              <Abzeichen art={m.status === "CONFIRMED" || m.status === "CORRECTED" ? "erfolg" : m.origin === "REVIEW" ? "erfolg" : "automatisch"}>
                {t(`ergebnisstatus.${m.status}` as Schluessel)}
              </Abzeichen>
            </label>
          ))}
        </fieldset>
      )}
      <Textbereich
        beschriftung={t("fall.kommentar")}
        hilfe={t("fall.kommentarMarkierung")}
        rows={2}
        value={kommentar}
        maxLength={2000}
        onChange={(e) => setzeKommentar(e.target.value)}
      />
      {auswahl && (
        <div className="reihe" role="group" aria-label={t("fall.markierungAendern")}>
          <Knopf groesse="klein" disabled={laeuft} onClick={() => aendern(auswahl.id, "CONFIRMED")}>
            {t("fall.markierungBestaetigen")}
          </Knopf>
          <Knopf groesse="klein" art="gefahr" disabled={laeuft} onClick={() => aendern(auswahl.id, "REJECTED")}>
            {t("fall.markierungVerwerfen")}
          </Knopf>
          <Knopf
            groesse="klein"
            art="leise"
            aria-pressed={modus?.art === "verschieben"}
            onClick={() => setzeModus(modus?.art === "verschieben" ? null : { art: "verschieben", id: auswahl.id })}
          >
            {t("fall.rahmenNeu")}
          </Knopf>
        </div>
      )}
      <div className="reihe-formular">
        <Auswahl
          beschriftung={t("fall.neueKlasse")}
          value={klassenwahl}
          onChange={(e) => setzeKlasse(e.target.value)}
          optionen={klassen.map((k) => ({ wert: `${k.object_set}/${k.label}`, text: k.label_text[sprache] }))}
        />
        <Knopf
          art="zweit"
          aria-pressed={modus?.art === "neu"}
          disabled={!klassenwahl}
          onClick={() => setzeModus(modus?.art === "neu" ? null : { art: "neu", klasse: klassenwahl })}
        >
          {t("fall.markierungErgaenzen")}
        </Knopf>
      </div>
      {modus && <Meldung art="hinweis">{modus.art === "neu" ? t("fall.rahmenHilfeNeu") : t("fall.rahmenHilfeVerschieben")}</Meldung>}
    </div>
  );
}

/* --- Aufnahmeart ---------------------------------------------------------------------------- */

function Aufnahmeart({ foto }: { foto: FotoDaten }) {
  const { t, sprache, zahl } = useSprache();
  const client = useQueryClient();
  const [art, setzeArt] = useState<string>(foto.capture_kind ?? "CLOSEUP");
  const [kommentar, setzeKommentar] = useState("");
  const festlegen = useMutation({
    mutationFn: () =>
      api<{ changed: boolean; new_jobs: string[] }>(`/api/v1/photos/${foto.id}/capture-kind`, {
        methode: "PUT",
        body: { capture_kind: art, comment: kommentar },
      }),
    onSuccess: () => {
      setzeKommentar("");
      void client.invalidateQueries({ queryKey: ["foto", foto.id] });
    },
  });
  return (
    <div className="stapel">
      <fieldset className="wahl-liste">
        <legend>{t("foto.aufnahmeart")}</legend>
        {AUFNAHMEARTEN.map((a) => (
          <label key={a} className="wahl" data-schlicht>
            <input type="radio" name="aufnahmeart" value={a} checked={art === a} onChange={() => setzeArt(a)} />
            <span className="wahl-name">{t(`aufnahmeart.${a}` as Schluessel)}</span>
            {foto.capture_kind === a && <Abzeichen art="neutral">{t("fall.aktuell")}</Abzeichen>}
          </label>
        ))}
      </fieldset>
      <p className="leise">{t("fall.aufnahmeartHilfe")}</p>
      <Textbereich beschriftung={t("fall.kommentar")} rows={2} value={kommentar} onChange={(e) => setzeKommentar(e.target.value)} />
      <div className="reihe">
        <Knopf art="zweit" laedt={festlegen.isPending} disabled={art === foto.capture_kind && foto.capture_kind_source === "REVIEW"} onClick={() => festlegen.mutate()}>
          {t("fall.aufnahmeartFestlegen")}
        </Knopf>
      </div>
      {festlegen.isError && <Meldung art="fehler">{fehlerText(festlegen.error, sprache, t("fehler.unbekannt"))}</Meldung>}
      {festlegen.data && (
        <Meldung art="erfolg">
          {festlegen.data.changed ? t("fall.aufnahmeartGesetzt", { anzahl: zahl(festlegen.data.new_jobs.length) }) : t("fall.aufnahmeartUnveraendert")}
        </Meldung>
      )}
    </div>
  );
}

/* --- Seite ---------------------------------------------------------------------------------- */

export function FallAnsicht() {
  const { projektId = "", fotoId = "", vorhersageId = "" } = useParams();
  const [suche] = useSearchParams();
  const navigieren = useNavigate();
  const client = useQueryClient();
  const { t, sprache, zahl } = useSprache();
  const daten = useFalldaten(fotoId);
  const liste = usePruefliste(projektId, suche.get("grund"), suche.get("taxon") ?? "");
  const pruefungId = suche.get("pruefung");
  const klassen = useQuery({ queryKey: ["markierungsklassen"], queryFn: () => api<Markierungsklasse[]>("/api/v1/marking-classes") });
  const deckung = useDeckungsklassen();
  const clustername = useClustername();

  const [reiter, setzeReiter] = useState<ReiterId>("art");
  const [wahlRoh, setzeWahl] = useState<{ fall: string; wahl: Wahl } | null>(null);
  const [kommentar, setzeKommentar] = useState("");
  const [markenKommentar, setzeMarkenKommentar] = useState("");
  const [marke, setzeMarke] = useState<string | null>(null);
  const [modus, setzeModusRoh] = useState<Rahmenmodus>(null);
  const [vergleich, setzeVergleich] = useState<Vergleich>({ schicht: null, anteil: 0.5 });
  const [gewaehlteEbenen, setzeEbenen] = useState<Ebenenstand>(START_EBENEN);
  // Ohne eigene Wahl zeigt die Begutachtung Rahmen der Erkennung nur im Reiter Markierungen.
  const [beruehrt, setzeBeruehrt] = useState<ReadonlySet<string>>(new Set());
  const ebenen = useMemo<Ebenenstand>(() => {
    const stand = { ...gewaehlteEbenen };
    for (const id of RAHMEN_EBENEN)
      if (!beruehrt.has(id))
        stand[id] = { deckkraft: stand[id]?.deckkraft ?? 1, sichtbar: reiter === "markierungen" || modus !== null };
    return stand;
  }, [gewaehlteEbenen, beruehrt, reiter, modus]);
  const [kuerzel, setzeKuerzel] = useState(false);
  const [ansage, setzeAnsage] = useState("");
  const kommentarFeld = useRef<HTMLTextAreaElement>(null);
  const suchfeld = useRef<HTMLInputElement>(null);
  const flaeche = useRef<HTMLDivElement>(null);

  const foto = daten.foto.data;
  const ergebnis = daten.arten.data?.find((e) => e.id === vorhersageId);
  const zweit = pruefungId ? liste.data?.pending_second.find((p) => p.id === pruefungId) : undefined;
  // Ein unsicherer Fall beginnt ohne Auswahl, damit niemand den ersten Kandidaten ungeprüft übernimmt.
  const gruende = liste.data?.items.find((f) => f.prediction.id === vorhersageId)?.reasons;
  const vorwahl = gruende !== undefined && !istUnsicher(gruende) && ergebnis?.top ? ergebnis.top : null;
  const wahl: Wahl | null =
    wahlRoh?.fall === vorhersageId ? wahlRoh.wahl : vorwahl ? { art: "kandidat", kandidat: vorwahl } : null;
  const faelle = liste.data?.items ?? [];
  const index = faelle.findIndex((f) => f.prediction.id === vorhersageId);
  const voriger = index > 0 ? faelle[index - 1] : undefined;
  const naechster = index >= 0 ? faelle[index + 1] : faelle[0];
  const weiter = useMemo(() => {
    const neu = new URLSearchParams(suche);
    neu.delete("pruefung");
    return neu;
  }, [suche]);
  const zurListe = `/begutachtung?${new URLSearchParams({ projekt: projektId, ...Object.fromEntries(weiter) }).toString()}`;
  const oeffne = (fall: Fall | undefined) => {
    if (fall) navigieren(fallPfad(projektId, fall, weiter));
  };

  useBrotkrumen(foto ? [{ text: foto.file_name }] : []);

  const setzeModus = (m: Rahmenmodus) => {
    setzeModusRoh(m);
    if (m?.art === "verschieben") setzeMarke(m.id);
  };

  const nachEntscheidung = (text: string) => {
    merkeBegutachtet(vorhersageId);
    setzeKommentar("");
    setzeAnsage(text);
    const folgender = faelle[index + 1] ?? (index > 0 ? faelle[index - 1] : undefined);
    void client.invalidateQueries({ queryKey: ["pruefliste"] });
    void client.invalidateQueries({ queryKey: ["foto", fotoId] });
    if (folgender && folgender.prediction.id !== vorhersageId) oeffne(folgender);
    else navigieren(zurListe);
  };

  const begutachten = useMutation({
    mutationFn: (art: "entscheiden" | "verwerfen") => {
      let body: Record<string, unknown> = { action: "verwerfen" };
      if (art === "entscheiden" && wahl) {
        if (wahl.art === "kandidat") {
          const inMenge = ergebnis?.prediction_set.some((k) => k.taxon_key === wahl.kandidat.taxon_key);
          if (wahl.kandidat.taxon_key === ergebnis?.top?.taxon_key) body = { action: "bestaetigen" };
          else if (inMenge) body = { action: "waehlen", taxon_key: wahl.kandidat.taxon_key };
          else body = { action: "anderes", taxon_id: wahl.kandidat.taxon_id };
        }
        else if (wahl.art === "rang") body = { action: "rang", rank: wahl.rang };
        else
          body = wahl.treffer.id
            ? { action: "anderes", taxon_id: wahl.treffer.id }
            : { action: "anderes", taxon_key: wahl.treffer.gbif_key, name: wahl.treffer.canonical_name };
      }
      return api<{ review: Pruefung }>(`/api/v1/species/${vorhersageId}/review`, {
        methode: "POST",
        body: { ...body, comment: kommentar },
      });
    },
    onSuccess: (antwort, art) => {
      const r = antwort.review;
      const name =
        art === "verwerfen" || !wahl
          ? t("fall.bestimmung")
          : wahl.art === "kandidat"
            ? wahl.kandidat.canonical_name
            : wahl.art === "rang"
              ? wahl.name
              : wahl.treffer.canonical_name;
      nachEntscheidung(
        r.status === "PENDING_SECOND"
          ? t("fall.ansageWartet", { name })
          : t("fall.ansage", { aktion: t(`pruefung.aktion.${r.action}` as Schluessel), name }),
      );
    },
  });

  const zweitpruefen = useMutation({
    mutationFn: (zustimmung: boolean) =>
      api(`/api/v1/reviews/${pruefungId}/second`, { methode: "POST", body: { agree: zustimmung, comment: kommentar } }),
    onSuccess: (_a, zustimmung) => {
      setzeKommentar("");
      void client.invalidateQueries({ queryKey: ["pruefliste"] });
      void client.invalidateQueries({ queryKey: ["foto", fotoId] });
      navigieren(zurListe, { state: { ansage: zustimmung ? t("fall.zugestimmt") : t("fall.abgelehnt") } });
    },
  });

  const markeAendern = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Record<string, unknown> }) =>
      api<Markierung>(`/api/v1/detections/${id}`, { methode: "PATCH", body: { ...body, comment: markenKommentar } }),
    onSuccess: (m) => {
      setzeMarkenKommentar("");
      setzeModusRoh(null);
      setzeAnsage(t("fall.markeGeaendert", { name: m.label_text[sprache], status: t(`ergebnisstatus.${m.status}` as Schluessel) }));
      void client.invalidateQueries({ queryKey: ["foto", fotoId] });
    },
  });
  const markeNeu = useMutation({
    mutationFn: ({ klasse, region }: { klasse: string; region: Region }) => {
      const [objektsatz, label] = klasse.split("/");
      return api<Markierung>(`/api/v1/photos/${fotoId}/detections`, {
        methode: "POST",
        body: { object_set: objektsatz, label, bbox: [region.x0, region.y0, region.x1, region.y1], comment: markenKommentar },
      });
    },
    onSuccess: (m) => {
      setzeMarkenKommentar("");
      setzeModusRoh(null);
      setzeMarke(m.id);
      setzeAnsage(t("fall.markeNeu", { name: m.label_text[sprache] }));
      void client.invalidateQueries({ queryKey: ["foto", fotoId] });
    },
  });

  const aktuelleStruktur = daten.struktur.data?.find((s) => s.current) ?? daten.struktur.data?.[0];
  const schichten = useMemo(
    () => strukturSchichten(aktuelleStruktur, ebenen, t, clustername),
    [aktuelleStruktur, ebenen, t, clustername],
  );
  const marken = useMemo(
    () =>
      markierungsSchichten(daten.markierungen.data ?? [], ebenen, (m) => m.label_text[sprache], t, {
        gewaehlt: marke,
        alle: true,
      }),
    [daten.markierungen.data, ebenen, marke, sprache, t],
  );
  const ebenenwahl: Ebene[] = [
    ...schichten.map((s) => ({ id: s.id, name: s.name, sichtbar: s.sichtbar, deckkraft: s.deckkraft })),
    ...marken.map((m) => ({ id: m.id, name: m.name, sichtbar: m.sichtbar, deckkraft: m.deckkraft })),
  ];
  const aendern = (id: string, aenderung: Partial<{ sichtbar: boolean; deckkraft: number }>) => {
    setzeBeruehrt((alt) => new Set(alt).add(id));
    setzeEbenen((alt) => ({ ...alt, [id]: { ...(ebenen[id] ?? { sichtbar: true, deckkraft: 1 }), ...aenderung } }));
  };

  const rahmenTexte: AuswahlTexte | undefined = modus
    ? {
        knopf: modus.art === "neu" ? t("fall.markierungErgaenzen") : t("fall.rahmenNeu"),
        anwenden: modus.art === "neu" ? t("fall.rahmenAnlegen") : t("fall.rahmenUebernehmen"),
        hilfe: modus.art === "neu" ? t("fall.rahmenHilfeNeu") : t("fall.rahmenHilfeVerschieben"),
      }
    : undefined;
  const rahmenAnwenden = (region: Region) => {
    if (modus?.art === "neu") markeNeu.mutate({ klasse: modus.klasse, region });
    else if (modus?.art === "verschieben")
      markeAendern.mutate({ id: modus.id, body: { bbox: [region.x0, region.y0, region.x1, region.y1] } });
  };

  const taste = (ereignis: globalThis.KeyboardEvent) => {
    if (!tasteGilt(ereignis)) return;
    const k = ereignis.key;
    if (k === "?") {
      setzeKuerzel((o) => !o);
    } else if (k === "n" && naechster && naechster.prediction.id !== vorhersageId) {
      oeffne(naechster);
    } else if (k === "p" && voriger) {
      oeffne(voriger);
    } else if (k === "k") {
      kommentarFeld.current?.focus();
    } else if (zweit) {
      if (k === "a") zweitpruefen.mutate(true);
      else if (k === "x") zweitpruefen.mutate(false);
      else return;
    } else if (reiter === "art" && ergebnis) {
      if (/^[1-9]$/.test(k)) {
        const kandidat = ergebnis.candidates[Number(k) - 1];
        if (!kandidat) return;
        setzeWahl({ fall: vorhersageId, wahl: { art: "kandidat", kandidat } });
        flaeche.current?.querySelector<HTMLInputElement>(`input[data-taste="${k}"]`)?.focus();
      } else if (k === "a" && wahl) begutachten.mutate("entscheiden");
      else if (k === "x") begutachten.mutate("verwerfen");
      else if (k === "/") suchfeld.current?.focus();
      else return;
    } else {
      return;
    }
    ereignis.preventDefault();
  };

  // Vor dem Zeichnen umstellen. Eine Taste direkt nach dem Wechsel des Falls träfe sonst noch den
  // Handler des vorigen Stands ohne Ergebnis und ginge verloren.
  const tastenRef = useRef(taste);
  useLayoutEffect(() => {
    tastenRef.current = taste;
  });
  useEffect(() => {
    const hoeren = (e: globalThis.KeyboardEvent) => tastenRef.current(e);
    document.addEventListener("keydown", hoeren);
    return () => document.removeEventListener("keydown", hoeren);
  }, []);

  if (daten.foto.isPending || daten.arten.isPending) {
    return (
      <div className="seite foto-seite" aria-busy="true">
        <Skelett zeilen={1} hoehe={32} />
        <div className="foto-raster">
          <div className="foto-platzhalter" />
          <Skelett zeilen={8} hoehe={20} />
        </div>
      </div>
    );
  }
  if (daten.foto.isError || !foto) {
    return (
      <div className="seite">
        <FehlerZustand fehler={daten.foto.error} erneut={() => void daten.foto.refetch()} />
      </div>
    );
  }
  if (!ergebnis) {
    return (
      <div className="seite">
        <LeerZustand titel={t("fall.nichtGefunden")} aktion={<Link to={zurListe}>{t("fall.zurListe")}</Link>} />
      </div>
    );
  }

  const fall = faelle[index];
  const abgeschlossen = !zweit && ergebnis.status !== "PROPOSED";
  const offenBeiMir = daten.pruefungen.data?.some((p) => p.target === "SPECIES" && p.target_id === ergebnis.id && p.status === "PENDING_SECOND");
  const fehler = begutachten.error ?? zweitpruefen.error ?? markeAendern.error ?? markeNeu.error;

  const inhalt: Record<ReiterId, ReactNode> = {
    art: (
      <div className="stapel">
        {zweit ? (
          <Zweitpruefung
            pruefung={zweit}
            kommentar={kommentar}
            setzeKommentar={setzeKommentar}
            kommentarFeld={kommentarFeld}
            antworten={(z) => zweitpruefen.mutate(z)}
            laeuft={zweitpruefen.isPending ? (zweitpruefen.variables ?? null) : null}
          />
        ) : abgeschlossen || offenBeiMir ? (
          <Meldung art="hinweis">{offenBeiMir ? t("fall.wartetZweite") : t("fall.schonBegutachtet")}</Meldung>
        ) : (
          <Entscheidung
            ergebnis={ergebnis}
            wahl={wahl}
            setzeWahl={(w) => setzeWahl({ fall: vorhersageId, wahl: w })}
            kommentar={kommentar}
            setzeKommentar={setzeKommentar}
            kommentarFeld={kommentarFeld}
            suchfeld={suchfeld}
            entscheiden={() => begutachten.mutate("entscheiden")}
            verwerfen={() => begutachten.mutate("verwerfen")}
            laeuft={begutachten.isPending ? (begutachten.variables ?? null) : null}
            vierAugen={Boolean(liste.data?.four_eyes)}
          />
        )}
        <Verlauf pruefungen={daten.pruefungen.data ?? []} />
      </div>
    ),
    markierungen: (
      <Markierungen
        markierungen={daten.markierungen.data}
        gewaehlt={marke}
        waehle={setzeMarke}
        klassen={klassen.data ?? []}
        modus={modus}
        setzeModus={setzeModus}
        aendern={(id, status) => markeAendern.mutate({ id, body: { status } })}
        laeuft={markeAendern.isPending}
        kommentar={markenKommentar}
        setzeKommentar={setzeMarkenKommentar}
      />
    ),
    cluster: <Clusterbenennung struktur={aktuelleStruktur} klassen={deckung.data ?? []} />,
    aufnahmeart: <Aufnahmeart foto={foto} />,
  };

  return (
    <div className="seite foto-seite fall-seite" ref={flaeche} data-fall={vorhersageId}>
      <div className="foto-kopf">
        <div className="foto-titel">
          <h1>{foto.file_name}</h1>
          <ul className="aufzaehlung">
            {zweit ? (
              <li>
                <Abzeichen art="hinweis">{t("fall.zweitpruefung")}</Abzeichen>
              </li>
            ) : (
              fall && (
                <li>
                  <Gruende gruende={fall.reasons} stichprobe={fall.random_sample} />
                </li>
              )
            )}
            {ergebnis?.model.startsWith("feldblick-simulator") && (
              <li>
                <Abzeichen art="automatisch">{t("ergebnis.simulator")}</Abzeichen>
              </li>
            )}
            {foto.capture_kind && <li>{t(`aufnahmeart.${foto.capture_kind}` as Schluessel)}</li>}
            <li>
              <Link to={`/fotos/${foto.id}`}>{t("fall.fotoOeffnen")}</Link>
            </li>
          </ul>
        </div>
        <nav className="foto-blaettern" aria-label={t("fall.blaettern")}>
          <Link className="knopf" data-art="leise" data-groesse="klein" to={zurListe}>
            {t("fall.zurListe")}
          </Link>
          {voriger && (
            <Knopf art="leise" groesse="klein" symbol={<ChevronLeft aria-hidden="true" />} onClick={() => oeffne(voriger)} aria-keyshortcuts="p">
              {t("fall.voriger")}
            </Knopf>
          )}
          {index >= 0 && (
            <span className="foto-position">{t("fall.position", { nummer: zahl(index + 1), anzahl: zahl(liste.data?.total ?? faelle.length) })}</span>
          )}
          {naechster && naechster.prediction.id !== vorhersageId && (
            <Knopf art="leise" groesse="klein" onClick={() => oeffne(naechster)} aria-keyshortcuts="n">
              {t("fall.naechster")}
              <ChevronRight aria-hidden="true" />
            </Knopf>
          )}
          <Knopf
            art="leise"
            groesse="klein"
            nurSymbol
            symbol={<Keyboard aria-hidden="true" />}
            aria-expanded={kuerzel}
            onClick={() => setzeKuerzel((o) => !o)}
          >
            {t("fall.kuerzel")}
          </Knopf>
        </nav>
      </div>
      <p className="nur-vorleser" aria-live="polite">
        {ansage}
      </p>
      {kuerzel && (
        <div className="tafel fall-kuerzel" role="note" aria-label={t("fall.kuerzel")}>
          <dl>
            <div><dt><kbd>1</kbd> … <kbd>9</kbd></dt><dd>{t("fall.kuerzel.wahl")}</dd></div>
            <div><dt><kbd>A</kbd></dt><dd>{t("fall.kuerzel.annehmen")}</dd></div>
            <div><dt><kbd>X</kbd></dt><dd>{t("fall.kuerzel.verwerfen")}</dd></div>
            <div><dt><kbd>/</kbd></dt><dd>{t("fall.kuerzel.suche")}</dd></div>
            <div><dt><kbd>K</kbd></dt><dd>{t("fall.kuerzel.kommentar")}</dd></div>
            <div><dt><kbd>N</kbd> <kbd>P</kbd></dt><dd>{t("fall.kuerzel.blaettern")}</dd></div>
          </dl>
          <Knopf art="leise" groesse="klein" nurSymbol symbol={<X aria-hidden="true" />} onClick={() => setzeKuerzel(false)}>
            {t("aktion.schliessen")}
          </Knopf>
        </div>
      )}
      {fehler && <Meldung art="fehler">{fehlerText(fehler, sprache, t("fehler.unbekannt"))}</Meldung>}
      <div className="foto-raster">
        <div
          className="foto-links"
          data-vergleich={vergleich.schicht ? "" : undefined}
          style={{ "--bildverhaeltnis": `${foto.width} / ${foto.height}` } as CSSProperties}
        >
          <Bildbetrachter
            key={foto.id}
            foto={foto}
            schichten={schichten}
            marken={marken}
            vergleich={vergleich}
            setzeVergleich={setzeVergleich}
            umschalten={(id) => aendern(id, { sichtbar: !(ebenen[id]?.sichtbar ?? false) })}
            auswahlAktiv={modus !== null}
            setzeAuswahlAktiv={(an) => {
              if (!an) setzeModusRoh(null);
              else if (!modus) {
                setzeReiter("markierungen");
                const erste = klassen.data?.[0];
                if (erste) setzeModusRoh({ art: "neu", klasse: `${erste.object_set}/${erste.label}` });
              }
            }}
            bestimmen={rahmenAnwenden}
            bestimmtGerade={markeNeu.isPending || markeAendern.isPending}
            hoehe="var(--betrachter-hoehe, 100%)"
            werkzeuge={ebenenwahl.length ? <Ebenenwahl ebenen={ebenenwahl} aendern={aendern} /> : null}
            auswahlTexte={rahmenTexte ?? { knopf: t("fall.markierungErgaenzen"), anwenden: t("fall.rahmenAnlegen"), hilfe: t("fall.rahmenHilfeNeu") }}
          />
          {/* Fundmeldungen der wahrscheinlichsten Arten helfen bei der Entscheidung. */}
          {ergebnis?.prior.cell && (
            /* Den Namen trägt der Kartenrahmen darin, ein zweiter Bereich gleichen Namens wäre doppelt. */
            <div className="foto-umkreis">
              <Abfragegebiet ergebnis={ergebnis} foto={foto} hoehe="100%" kompakt />
            </div>
          )}
        </div>
        <aside className="foto-rechts" aria-label={t("fall.bearbeiten")}>
          <Reiter
            beschriftung={t("fall.bearbeiten")}
            aktiv={reiter}
            wechsel={(id) => setzeReiter(id as ReiterId)}
            eintraege={REITER.map((id) => ({ id, titel: t(`fall.reiter.${id}` as Schluessel), inhalt: inhalt[id] }))}
          />
        </aside>
      </div>
    </div>
  );
}
