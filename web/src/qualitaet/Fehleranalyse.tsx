import { useQuery } from "@tanstack/react-query";
import { Download, ImageOff, RotateCcw } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import { Abzeichen, Auswahl, Chip, Knopf, Textfeld } from "../components/Grundbausteine";
import { FehlerZustand, LeerZustand, Skelett } from "../components/Zustaende";
import { useSprache, type Schluessel } from "../i18n";
import type { Projekt } from "../pages/Projekte";
import { useFormat } from "./gemeinsam";
import type { Fehlerfall, Fehlerquelle, Fehlerseite } from "./typen";

/*
 * Fehleranalyse über Validierungsläufe und Begutachtungen. Jeder Filter läuft auf dem Server,
 * der Export liefert dieselben Fälle als CSV mit Urheber und Lizenz.
 */

const SEITE = 48;
const AUFNAHMEARTEN = ["CLOSEUP", "TOPDOWN", "OBLIQUE", "LANDSCAPE", "AERIAL"] as const;
const BEFUNDE = ["unscharf", "ueberbelichtet", "unterbelichtet", "aufloesung_gering"] as const;

interface Filter {
  quelle: Fehlerquelle;
  projekt: string;
  richtig: string;
  vorgeschlagen: string;
  von: string;
  bis: string;
  aufnahmeart: string;
  befund: string;
}

const LEER: Filter = { quelle: "alle", projekt: "", richtig: "", vorgeschlagen: "", von: "", bis: "", aufnahmeart: "", befund: "" };

function parameter(f: Filter): URLSearchParams {
  const p = new URLSearchParams({ source: f.quelle });
  if (f.projekt) p.set("project_id", f.projekt);
  if (f.richtig.trim()) p.set("expected", f.richtig.trim());
  if (f.vorgeschlagen.trim()) p.set("predicted", f.vorgeschlagen.trim());
  // Die Felder nehmen Prozent, die Schnittstelle einen Anteil.
  if (f.von !== "") p.set("min_probability", String(Math.min(Math.max(Number(f.von), 0), 100) / 100));
  if (f.bis !== "") p.set("max_probability", String(Math.min(Math.max(Number(f.bis), 0), 100) / 100));
  if (f.aufnahmeart) p.set("capture_kind", f.aufnahmeart);
  if (f.befund) p.set("quality", f.befund);
  return p;
}

function Fall({ fall }: { fall: Fehlerfall }) {
  const { t, datum } = useSprache();
  const { anteil } = useFormat();
  const ziel = fall.source === "lauf" && fall.run_id ? `/qualitaet/laeufe/${fall.run_id}` : fall.photo_id ? `/fotos/${fall.photo_id}` : null;
  return (
    <li>
      <figure>
        {fall.image ? (
          <img src={fall.image} alt={t("fehleranalyse.bildAlt", { richtig: fall.expected ?? t("fehleranalyse.verworfen") })} loading="lazy" />
        ) : (
          <span className="fehlergalerie-ohne">
            <ImageOff aria-hidden="true" />
            {t("bericht.ohneBild")}
          </span>
        )}
        <figcaption>
          <span className="fehler-quelle">
            <Abzeichen art="neutral">{t(`fehleranalyse.quelle_${fall.source}` as Schluessel)}</Abzeichen>
            {fall.created_at && <span className="leise">{datum(fall.created_at)}</span>}
          </span>
          <span className="fehler-paar">
            <span className="fehler-richtig">
              <span className="fehler-etikett">{t("bericht.richtig")}</span>
              {fall.expected ? <i>{fall.expected}</i> : <span>{t("fehleranalyse.verworfen")}</span>}
            </span>
            <span className="fehler-falsch">
              <span className="fehler-etikett">{t("bericht.vorgeschlagen")}</span>
              <i>{fall.predicted}</i>
            </span>
          </span>
          <span className="fehler-wert">
            {fall.probability !== null && t("bericht.mitWahrscheinlichkeit", { wert: anteil(fall.probability, 0) })}
            {fall.set_size !== null && ` · ${t("fehleranalyse.menge", { anzahl: String(fall.set_size) })}`}
            {fall.in_set !== null && ` · ${fall.in_set ? t("bericht.inMenge") : t("bericht.nichtInMenge")}`}
          </span>
          {(fall.capture_kind || fall.quality.length > 0) && (
            <span className="fehler-merkmale">
              {fall.capture_kind && <span>{t(`aufnahmeart.${fall.capture_kind}` as Schluessel)}</span>}
              {fall.quality.map((b) => (
                <span key={b}>{t(`befundkurz.${b}` as Schluessel)}</span>
              ))}
            </span>
          )}
          <span className="fehler-nachweis">
            {[fall.creator, fall.license].filter(Boolean).join(", ")}
            {ziel && (
              <>
                {" "}
                <Link to={ziel}>{fall.source === "lauf" ? t("fehleranalyse.zumLauf") : t("fehleranalyse.zumFoto")}</Link>
              </>
            )}
          </span>
        </figcaption>
      </figure>
    </li>
  );
}

export function FehlerBereich() {
  const { t, zahl } = useSprache();
  const [entwurf, setzeEntwurf] = useState<Filter>(LEER);
  const [filter, setzeFilter] = useState<Filter>(LEER);
  const [seiten, setzeSeiten] = useState(1);
  const projekte = useQuery({ queryKey: ["projekte"], queryFn: () => api<Projekt[]>("/api/v1/projects") });
  const suche = useMemo(() => parameter(filter), [filter]);
  const abfrage = useQuery({
    queryKey: ["qualitaet", "fehler", suche.toString(), seiten],
    queryFn: () => api<Fehlerseite>(`/api/v1/quality/errors?${suche.toString()}&limit=${SEITE * seiten}`),
    placeholderData: (vorher) => vorher,
  });
  const anwenden = (neu: Filter) => {
    setzeEntwurf(neu);
    setzeFilter(neu);
    setzeSeiten(1);
  };
  const feld = (name: keyof Filter) => ({
    value: entwurf[name],
    onChange: (e: { target: { value: string } }) => setzeEntwurf({ ...entwurf, [name]: e.target.value }),
  });
  const gesetzt = JSON.stringify(filter) !== JSON.stringify(LEER);
  return (
    <div className="fehleranalyse">
      <form
        className="fehler-filter"
        aria-label={t("fehleranalyse.filter")}
        onSubmit={(e) => {
          e.preventDefault();
          anwenden(entwurf);
        }}
      >
        <Auswahl
          beschriftung={t("fehleranalyse.quelle")}
          optionen={(["alle", "lauf", "begutachtung"] as const).map((q) => ({ wert: q, text: t(`fehleranalyse.quelle_${q}` as Schluessel) }))}
          value={entwurf.quelle}
          onChange={(e) => setzeEntwurf({ ...entwurf, quelle: e.target.value as Fehlerquelle })}
        />
        <Auswahl
          beschriftung={t("fehleranalyse.projekt")}
          optionen={[{ wert: "", text: t("fehleranalyse.alleProjekte") }, ...(projekte.data ?? []).map((p) => ({ wert: p.id, text: p.name }))]}
          {...feld("projekt")}
        />
        <Textfeld beschriftung={t("fehleranalyse.richtig")} {...feld("richtig")} />
        <Textfeld beschriftung={t("fehleranalyse.vorgeschlagen")} {...feld("vorgeschlagen")} />
        <Textfeld beschriftung={t("fehleranalyse.von")} type="number" min={0} max={100} inputMode="numeric" {...feld("von")} />
        <Textfeld beschriftung={t("fehleranalyse.bis")} type="number" min={0} max={100} inputMode="numeric" {...feld("bis")} />
        <Auswahl
          beschriftung={t("fehleranalyse.aufnahmeart")}
          optionen={[{ wert: "", text: t("fehleranalyse.alle") }, ...AUFNAHMEARTEN.map((a) => ({ wert: a, text: t(`aufnahmeart.${a}` as Schluessel) }))]}
          {...feld("aufnahmeart")}
        />
        <Auswahl
          beschriftung={t("fehleranalyse.befund")}
          optionen={[{ wert: "", text: t("fehleranalyse.alle") }, ...BEFUNDE.map((b) => ({ wert: b, text: t(`befundkurz.${b}` as Schluessel) }))]}
          {...feld("befund")}
        />
        <div className="fehler-filter-knoepfe">
          <Knopf art="haupt" type="submit">
            {t("fehleranalyse.anwenden")}
          </Knopf>
          {gesetzt && (
            <Knopf symbol={<RotateCcw aria-hidden="true" />} onClick={() => anwenden(LEER)}>
              {t("fehleranalyse.zuruecksetzen")}
            </Knopf>
          )}
        </div>
      </form>
      {abfrage.data && abfrage.data.pairs.length > 0 && (
        <div className="fehler-paare">
          <span className="fehler-paare-titel">{t("fehleranalyse.paare")}</span>
          <ul>
            {abfrage.data.pairs.slice(0, 8).map((p) => (
              <li key={`${p.expected}-${p.predicted}`}>
                <Chip
                  gedrueckt={filter.richtig === (p.expected ?? "") && filter.vorgeschlagen === (p.predicted ?? "")}
                  onClick={() => anwenden({ ...filter, richtig: p.expected ?? "", vorgeschlagen: p.predicted ?? "" })}
                >
                  <i>{p.expected ?? t("fehleranalyse.verworfen")}</i>
                  <span aria-hidden="true">{" → "}</span>
                  <span className="nur-vorleser">{t("fehleranalyse.statt")}</span>
                  <i>{p.predicted}</i> <span className="chip-zahl">{zahl(p.count)}</span>
                </Chip>
              </li>
            ))}
          </ul>
        </div>
      )}
      {abfrage.isPending ? (
        <Skelett zeilen={2} hoehe={200} />
      ) : abfrage.isError ? (
        <FehlerZustand fehler={abfrage.error} erneut={() => void abfrage.refetch()} />
      ) : abfrage.data.total === 0 ? (
        <LeerZustand
          titel={gesetzt ? t("fehleranalyse.leerGefiltert") : t("fehleranalyse.leer")}
          text={gesetzt ? t("fehleranalyse.leerGefiltertText") : t("fehleranalyse.leerText")}
          aktion={gesetzt ? <Knopf onClick={() => anwenden(LEER)}>{t("fehleranalyse.zuruecksetzen")}</Knopf> : undefined}
        />
      ) : (
        <>
          <div className="fehler-ergebnis">
            <p aria-live="polite">{t("fehleranalyse.anzahl", { gezeigt: zahl(abfrage.data.cases.length), gesamt: zahl(abfrage.data.total) })}</p>
            <a className="knopf" data-art="zweit" data-groesse="klein" href={`/api/v1/quality/errors.csv?${suche.toString()}`} download="schwierige-faelle.csv">
              <Download aria-hidden="true" />
              {t("fehleranalyse.export")}
            </a>
          </div>
          <ul className="fehlergalerie">
            {abfrage.data.cases.map((f) => (
              <Fall key={f.id} fall={f} />
            ))}
          </ul>
          {abfrage.data.cases.length < abfrage.data.total && (
            <Knopf laedt={abfrage.isFetching} onClick={() => setzeSeiten(seiten + 1)}>
              {t("fehleranalyse.mehr", { anzahl: zahl(Math.min(SEITE, abfrage.data.total - abfrage.data.cases.length)) })}
            </Knopf>
          )}
        </>
      )}
    </div>
  );
}
