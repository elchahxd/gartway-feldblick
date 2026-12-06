import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Upload } from "lucide-react";
import { useId, useRef, useState } from "react";
import { Link } from "react-router";
import { api, ApiFehler } from "../api/client";
import { kontrast } from "../api/sitzung";
import { Abzeichen, Auswahl, Knopf, Meldung, Textfeld } from "../components/Grundbausteine";
import { FehlerZustand, fehlerText, Skelett } from "../components/Zustaende";
import { useSprache, type Schluessel } from "../i18n";
import { Signet } from "../shell/Rahmen";
import type { Instanzeinstellungen } from "./typen";
import { SensibleTaxa } from "./Sensibel";

type Werte = Record<string, string>;

interface Feld {
  pfad: string;
  art: "zahl" | "text" | "auswahl";
  optionen?: { wert: string; text: string }[];
  hilfe?: string;
  leerIstNull?: boolean;
}

function lesen(einstellungen: Instanzeinstellungen, pfad: string): string {
  const wert = pfad.split(".").reduce<unknown>((ziel, teil) => (ziel && typeof ziel === "object" ? (ziel as Record<string, unknown>)[teil] : undefined), einstellungen);
  return wert === null || wert === undefined ? "" : String(wert);
}

function setzen(ziel: Record<string, unknown>, pfad: string, wert: unknown): void {
  const teile = pfad.split(".");
  let knoten = ziel;
  for (const teil of teile.slice(0, -1)) {
    knoten[teil] = (knoten[teil] as Record<string, unknown> | undefined) ?? {};
    knoten = knoten[teil] as Record<string, unknown>;
  }
  knoten[teile[teile.length - 1] ?? pfad] = wert;
}

/* Ein Abschnitt der Einstellungen mit eigenem Speichern. Gesendet werden nur geänderte Werte. */
function Abschnittsformular({ id, einstellungen, felder }: { id: string; einstellungen: Instanzeinstellungen; felder: Feld[] }) {
  const { t, sprache } = useSprache();
  const client = useQueryClient();
  const start = (): Werte => Object.fromEntries(felder.map((f) => [f.pfad, lesen(einstellungen, f.pfad)]));
  const [werte, setzeWerte] = useState<Werte>(start);
  const [gespeichert, setzeGespeichert] = useState(false);
  const aenderungen = () => {
    const ziel: Record<string, unknown> = {};
    for (const f of felder) {
      const roh = werte[f.pfad] ?? "";
      if (roh === lesen(einstellungen, f.pfad)) continue;
      const wert = f.art === "zahl" ? Number(roh.replace(",", ".")) : roh === "" && f.leerIstNull ? null : roh;
      setzen(ziel, f.pfad, wert);
    }
    return ziel;
  };
  const speichern = useMutation({
    mutationFn: () => api<Instanzeinstellungen>("/api/v1/admin/settings", { methode: "PATCH", body: aenderungen() }),
    onSuccess: (neu) => {
      client.setQueryData(["betrieb", "einstellungen"], neu);
      void client.invalidateQueries({ queryKey: ["instanz"] });
      setzeGespeichert(true);
    },
  });
  const felderFehler = speichern.error instanceof ApiFehler ? speichern.error.felder : [];
  return (
    <form
      className="formular-raster"
      aria-labelledby={`titel-${id}`}
      onSubmit={(e) => {
        e.preventDefault();
        speichern.mutate();
      }}
    >
      {felder.map((f) => {
        const beschriftung = t(`einstellung.${f.pfad}` as Schluessel);
        const fehler = felderFehler.includes(f.pfad) ? t("betrieb.wertUngueltig") : undefined;
        const aendern = (wert: string) => {
          setzeGespeichert(false);
          setzeWerte((alt) => ({ ...alt, [f.pfad]: wert }));
        };
        return f.art === "auswahl" ? (
          <Auswahl key={f.pfad} beschriftung={beschriftung} hilfe={f.hilfe} value={werte[f.pfad]} optionen={f.optionen ?? []} onChange={(e) => aendern(e.target.value)} />
        ) : (
          <Textfeld key={f.pfad} beschriftung={beschriftung} hilfe={f.hilfe} fehler={fehler} inputMode={f.art === "zahl" ? "decimal" : undefined} value={werte[f.pfad]} onChange={(e) => aendern(e.target.value)} />
        );
      })}
      <div className="formular-fuss">
        <Knopf type="submit" art="haupt" laedt={speichern.isPending}>
          {t("betrieb.speichern")}
        </Knopf>
        {gespeichert && <span className="ergebnis-fein" role="status">{t("betrieb.gespeichert")}</span>}
      </div>
      {speichern.isError && <Meldung art="fehler">{fehlerText(speichern.error, sprache, t("betrieb.speichernFehler"))}</Meldung>}
    </form>
  );
}

function Akzentfarbe({ einstellungen }: { einstellungen: Instanzeinstellungen }) {
  const { t, sprache, zahl } = useSprache();
  const client = useQueryClient();
  const [farbe, setzeFarbe] = useState(einstellungen.accent_color);
  const gueltig = /^#[0-9a-fA-F]{6}$/.test(farbe);
  const flaeche = gueltig ? Math.min(kontrast(farbe, "#ffffff"), kontrast(farbe, "#f7f8f7")) : 0;
  const schrift = gueltig ? Math.max(kontrast(farbe, "#ffffff"), kontrast(farbe, "#161a18")) : 0;
  const schriftfarbe = gueltig && kontrast(farbe, "#ffffff") >= kontrast(farbe, "#161a18") ? "#ffffff" : "#161a18";
  const reicht = flaeche >= 4.5 && schrift >= 4.5;
  const speichern = useMutation({
    mutationFn: () => api<Instanzeinstellungen>("/api/v1/admin/settings", { methode: "PATCH", body: { accent_color: farbe } }),
    onSuccess: (neu) => {
      client.setQueryData(["betrieb", "einstellungen"], neu);
      void client.invalidateQueries({ queryKey: ["instanz"] });
    },
  });
  const farbfeld = useId();
  return (
    <div className="akzentwahl">
      <div className="akzentwahl-eingabe">
        <label htmlFor={farbfeld} className="feld-beschriftung">
          {t("einstellung.accent_color")}
        </label>
        <div className="reihe-eng">
          <input id={farbfeld} type="color" className="farbwahl" value={gueltig ? farbe : "#000000"} onChange={(e) => setzeFarbe(e.target.value)} />
          <Textfeld beschriftung={t("betrieb.farbwert")} value={farbe} maxLength={7} spellCheck={false} onChange={(e) => setzeFarbe(e.target.value.trim())} fehler={gueltig ? undefined : t("betrieb.farbeFormat")} />
        </div>
      </div>
      <div className="akzentwahl-probe" aria-live="polite">
        {gueltig && (
          <>
            <div className="akzent-muster">
              <span className="akzent-knopf" style={{ backgroundColor: farbe, color: schriftfarbe }}>
                {t("betrieb.beispielKnopf")}
              </span>
              <span className="akzent-verweis" style={{ color: farbe }}>
                {t("betrieb.beispielVerweis")}
              </span>
            </div>
            <ul className="kontrastliste">
              <li>
                <Abzeichen art={flaeche >= 4.5 ? "erfolg" : "fehler"}>{zahl(flaeche, 1)} : 1</Abzeichen> {t("betrieb.kontrastFlaeche")}
              </li>
              <li>
                <Abzeichen art={schrift >= 4.5 ? "erfolg" : "fehler"}>{zahl(schrift, 1)} : 1</Abzeichen> {t("betrieb.kontrastSchrift")}
              </li>
            </ul>
            {!reicht && <Meldung art="warnung">{t("betrieb.kontrastZuGering")}</Meldung>}
          </>
        )}
      </div>
      <div className="formular-fuss">
        <Knopf art="haupt" disabled={!gueltig || !reicht || farbe.toLowerCase() === einstellungen.accent_color} laedt={speichern.isPending} onClick={() => speichern.mutate()}>
          {t("betrieb.farbeUebernehmen")}
        </Knopf>
      </div>
      {speichern.isError && <Meldung art="fehler">{fehlerText(speichern.error, sprache, t("betrieb.speichernFehler"))}</Meldung>}
    </div>
  );
}

function Logo({ einstellungen }: { einstellungen: Instanzeinstellungen }) {
  const { t, sprache } = useSprache();
  const client = useQueryClient();
  const datei = useRef<HTMLInputElement>(null);
  const [entfernt, setzeEntfernt] = useState<string[] | null>(null);
  const hochladen = useMutation({
    mutationFn: (svg: string | null) =>
      api<{ logo_svg: string | null; removed_elements: string[]; removed_attributes: string[] }>("/api/v1/admin/settings/logo", { methode: "PUT", body: { svg } }),
    onSuccess: (ergebnis) => {
      setzeEntfernt(ergebnis.logo_svg ? [...ergebnis.removed_elements, ...ergebnis.removed_attributes] : null);
      void client.invalidateQueries({ queryKey: ["betrieb", "einstellungen"] });
      void client.invalidateQueries({ queryKey: ["instanz"] });
    },
  });
  const grund = hochladen.error instanceof ApiFehler && hochladen.error.code === "logo_ungueltig" ? hochladen.error.felder[0] : undefined;
  return (
    <div className="logowahl">
      <div className="logo-vorschau" aria-hidden="true">
        <Signet logo={einstellungen.logo_svg} />
      </div>
      <div className="abschnitt">
        <p className="feld-beschriftung">{t("einstellung.logo_svg")}</p>
        <p className="feld-hilfe">{t("betrieb.logoHilfe")}</p>
        <input
          ref={datei}
          type="file"
          accept=".svg,image/svg+xml"
          className="nur-vorleser"
          aria-label={t("betrieb.logoDatei")}
          onChange={async (e) => {
            const gewaehlt = e.target.files?.[0];
            if (!gewaehlt) return;
            hochladen.mutate(await gewaehlt.text());
            e.target.value = "";
          }}
        />
        <div className="reihe-eng">
          <Knopf symbol={<Upload aria-hidden="true" />} laedt={hochladen.isPending} onClick={() => datei.current?.click()}>
            {t("betrieb.logoHochladen")}
          </Knopf>
          {einstellungen.logo_svg && (
            <Knopf art="leise" onClick={() => hochladen.mutate(null)}>
              {t("betrieb.logoEntfernen")}
            </Knopf>
          )}
        </div>
        {entfernt && entfernt.length > 0 && <Meldung art="hinweis">{t("betrieb.logoBereinigt", { teile: entfernt.join(", ") })}</Meldung>}
        {entfernt && entfernt.length === 0 && <Meldung art="erfolg">{t("betrieb.logoSauber")}</Meldung>}
        {hochladen.isError && (
          <Meldung art="fehler">{grund ? t(`betrieb.logoGrund_${grund}` as Schluessel) : fehlerText(hochladen.error, sprache, t("betrieb.speichernFehler"))}</Meldung>
        )}
      </div>
    </div>
  );
}

function Abschnitt({ id, titel, text, children }: { id: string; titel: string; text?: string; children: React.ReactNode }) {
  return (
    <section className="tafel abschnitt einstellungsabschnitt" aria-labelledby={`titel-${id}`}>
      <div>
        <h2 id={`titel-${id}`}>{titel}</h2>
        {text && <p className="abschnitt-text">{text}</p>}
      </div>
      {children}
    </section>
  );
}

export function EinstellungenBereich() {
  const { t } = useSprache();
  const abfrage = useQuery({ queryKey: ["betrieb", "einstellungen"], queryFn: () => api<Instanzeinstellungen>("/api/v1/admin/settings") });
  if (abfrage.isPending) return <Skelett zeilen={10} hoehe={24} />;
  if (abfrage.isError) return <FehlerZustand fehler={abfrage.error} erneut={() => void abfrage.refetch()} />;
  const e = abfrage.data;
  const lizenzen = ["CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0", "intern"].map((w) => ({ wert: w, text: t(`lizenz.${w}` as Schluessel) }));
  return (
    <div className="betrieb-inhalt">
      <Abschnitt id="erscheinung" titel={t("betrieb.erscheinung")} text={t("betrieb.erscheinungText")}>
        <Abschnittsformular
          id="erscheinung"
          einstellungen={e}
          felder={[
            { pfad: "instance_name", art: "text", hilfe: t("betrieb.hilfe_instance_name") },
            { pfad: "banner_text", art: "text", hilfe: t("betrieb.hilfe_banner_text"), leerIstNull: true },
            { pfad: "banner_text_en", art: "text", hilfe: t("betrieb.hilfe_banner_text_en"), leerIstNull: true },
          ]}
        />
        <Akzentfarbe key={e.accent_color} einstellungen={e} />
        <Logo einstellungen={e} />
      </Abschnitt>
      <Abschnitt id="abfragen" titel={t("betrieb.abfragen")} text={t("betrieb.abfragenText")}>
        <Abschnittsformular
          id="abfragen"
          einstellungen={e}
          felder={[
            { pfad: "query_grid_degrees", art: "zahl", hilfe: t("betrieb.hilfe_query_grid_degrees") },
            { pfad: "sensitive_grid_degrees", art: "zahl", hilfe: t("betrieb.hilfe_sensitive_grid_degrees") },
            { pfad: "prior_radius_km", art: "zahl", hilfe: t("betrieb.hilfe_prior_radius_km") },
            { pfad: "prior_years", art: "zahl", hilfe: t("betrieb.hilfe_prior_years") },
          ]}
        />
      </Abschnitt>
      <Abschnitt id="sensibel" titel={t("sensibel.titel")} text={t("sensibel.text")}>
        <SensibleTaxa />
      </Abschnitt>
      <Abschnitt id="aufbewahrung" titel={t("betrieb.aufbewahrung")} text={t("betrieb.aufbewahrungText")}>
        <Abschnittsformular
          id="aufbewahrung"
          einstellungen={e}
          felder={[
            { pfad: "retention.photos_days", art: "zahl", hilfe: t("betrieb.hilfe_photos_days") },
            { pfad: "retention.exports_days", art: "zahl" },
            { pfad: "retention.external_cache_days", art: "zahl", hilfe: t("betrieb.hilfe_external_cache_days") },
            { pfad: "retention.sessions_days", art: "zahl" },
            { pfad: "retention.logs_days", art: "zahl", hilfe: t("betrieb.hilfe_logs_days") },
          ]}
        />
      </Abschnitt>
      <Abschnitt id="fotos" titel={t("betrieb.fotosUndBeschreibung")} text={t("betrieb.fotosUndBeschreibungText")}>
        <Abschnittsformular
          id="fotos"
          einstellungen={e}
          felder={[
            { pfad: "default_photo_license", art: "auswahl", optionen: lizenzen },
            {
              pfad: "summary.unsupported",
              art: "auswahl",
              optionen: [
                { wert: "entfernen", text: t("betrieb.unbelegtEntfernen") },
                { wert: "markieren", text: t("betrieb.unbelegtMarkieren") },
              ],
            },
            { pfad: "summary.min_evidence", art: "zahl", hilfe: t("betrieb.hilfe_min_evidence") },
            { pfad: "summary.token_budget", art: "zahl", hilfe: t("betrieb.hilfe_token_budget") },
          ]}
        />
      </Abschnitt>
      <p className="quelle">
        {t("betrieb.einstellungenSchwellen")} <Link to="/betrieb/modelle">{t("betrieb.zuDenSchwellen")}</Link>
      </p>
    </div>
  );
}
