import { Check, Plus, ScanSearch, Trash2 } from "lucide-react";
import { useState, type ReactNode } from "react";
import {
  Abzeichen,
  Auswahl,
  Chip,
  Datumsfeld,
  Knopf,
  Kontrollkasten,
  Meldung,
  Textbereich,
  Textfeld,
  Tooltip,
} from "../components/Grundbausteine";
import { Dialog, Reiter, Tabelle, type Spalte } from "../components/Struktur";
import { Ebenenwahl, Intervall, Legende, Regler, Wahrscheinlichkeiten, type Ebene } from "../components/Daten";
import { Betrachterrahmen, Kartenrahmen } from "../components/Rahmen";
import { Zettelstapel } from "../components/Bestimmungszettel";
import { FehlerZustand, GpuWartezustand, LeerZustand, Skelett } from "../components/Zustaende";
import { ApiFehler } from "../api/client";
import { useSprache } from "../i18n";

/*
 * Komponentenübersicht für Administration und Entwicklung. Alle Werte auf dieser Seite sind
 * Beispiele zur Prüfung der Bausteine und als solche beschriftet.
 */

function Muster({ titel, children }: { titel: string; children: ReactNode }) {
  return (
    <section className="muster" aria-labelledby={`muster-${titel}`}>
      <h2 id={`muster-${titel}`}>{titel}</h2>
      <div className="muster-flaeche">{children}</div>
    </section>
  );
}

/* Clusterkarte als Beispiel: vier Cluster in den ersten Datenfarben auf dem Lichttisch. */
function Clusterbeispiel() {
  const zellen = [];
  for (let y = 0; y < 14; y += 1) {
    for (let x = 0; x < 24; x += 1) {
      const wert = Math.sin(x * 0.45) + Math.cos(y * 0.6 + x * 0.12) + (y > 9 ? 1.4 : 0);
      const cluster = wert > 1.6 ? 4 : wert > 0.7 ? 3 : wert > -0.4 ? 1 : 2;
      zellen.push(<rect key={`${x}-${y}`} x={x * 20} y={y * 20} width="20" height="20" className={`cluster-${cluster}`} />);
    }
  }
  return (
    <svg className="beispiel-svg" viewBox="0 0 480 280" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      {zellen}
    </svg>
  );
}

/* Erhebungsgebiet mit Probeflächen als Beispiel in einer leeren Karte. */
function Kartenbeispiel() {
  const flaechen = [];
  for (let y = 0; y < 4; y += 1) {
    for (let x = 0; x < 6; x += 1) {
      flaechen.push(<rect key={`${x}-${y}`} x={90 + x * 56} y={70 + y * 46} width="14" height="14" className={(x + y) % 4 === 0 ? "karte-flaeche-foto" : "karte-flaeche"} />);
    }
  }
  return (
    <svg className="beispiel-svg" viewBox="0 0 480 300" preserveAspectRatio="xMidYMid meet" aria-hidden="true">
      <path d="M60 60 L420 40 L440 250 L80 270 Z" className="karte-gebiet" />
      {flaechen}
    </svg>
  );
}

interface Beispielzeile {
  id: string;
  art: string;
  fotos: number;
  anteil: number;
}

const ZEILEN: Beispielzeile[] = [
  { id: "1", art: "Centaurea jacea", fotos: 14, anteil: 0.31 },
  { id: "2", art: "Leucanthemum vulgare", fotos: 9, anteil: 0.18 },
  { id: "3", art: "Knautia arvensis", fotos: 6, anteil: 0.12 },
  { id: "4", art: "Galium album", fotos: 21, anteil: 0.07 },
];

export function Gestaltung() {
  const { t, sprache, prozent } = useSprache();
  const de = sprache === "de";
  const [dialog, setzeDialog] = useState(false);
  const [gpuBereit] = useState(() => new Date(Date.now() + 4 * 60_000).toISOString());
  const [reiter, setzeReiter] = useState("arten");
  const [regler, setzeRegler] = useState(50);
  const [chips, setzeChips] = useState<string[]>(["unsicher"]);
  const [ebenen, setzeEbenen] = useState<Ebene[]>([
    { id: "original", name: de ? "Original" : "Original", sichtbar: true, deckkraft: 1 },
    { id: "pca", name: de ? "Merkmalskarte PCA" : "Feature map PCA", sichtbar: true, deckkraft: 0.6 },
    { id: "cluster", name: "Cluster", sichtbar: false, deckkraft: 0.5 },
  ]);
  const spalten: Spalte<Beispielzeile>[] = [
    { id: "art", titel: de ? "Art" : "Species", wert: (z) => z.art, anzeige: (z) => <span className="art">{z.art}</span> },
    { id: "fotos", titel: de ? "Fotos" : "Photos", wert: (z) => z.fotos, zahl: true },
    { id: "anteil", titel: de ? "Deckung" : "Cover", wert: (z) => z.anteil, zahl: true, anzeige: (z) => prozent(z.anteil) },
  ];
  const chip = (id: string, text: string) => (
    <Chip
      gedrueckt={chips.includes(id)}
      onClick={() => setzeChips((alt) => (alt.includes(id) ? alt.filter((c) => c !== id) : [...alt, id]))}
    >
      {text}
    </Chip>
  );
  return (
    <div className="seite gestaltung">
      <div className="seite-kopf">
        <div>
          <h1>{t("gestaltung.titel")}</h1>
          <p>{t("gestaltung.einleitung")}</p>
        </div>
      </div>

      <Muster titel={de ? "Farben" : "Colours"}>
        <div className="farbfelder">
          {["grau-25", "grau-100", "grau-300", "grau-500", "grau-700", "grau-900", "akzent", "lichttisch"].map((f) => (
            <div className="farbfeld" key={f}>
              <span className={`farbfeld-flaeche farbe-${f}`} />
              <code>{f}</code>
            </div>
          ))}
        </div>
        <Legende
          titel={de ? "Datenfarben nach Okabe-Ito" : "Data colours after Okabe-Ito"}
          eintraege={[1, 2, 3, 4, 5, 6, 7, 8].map((n) => ({ text: `daten-${n}`, farbe: `var(--daten-${n})` }))}
        />
        <Legende titel={de ? "Stetige Skala viridis" : "Continuous scale viridis"} verlauf={{ von: "0", bis: "1" }} />
      </Muster>

      <Muster titel={de ? "Schrift" : "Type"}>
        <div className="schriftproben">
          <p className="probe-2xl tabellarisch">12,4 Blüten/m²</p>
          <p className="probe-xl">{de ? "Erhebung Saum Nord, Juni" : "Survey north margin, June"}</p>
          <p className="probe-l">{de ? "Zusammensetzung je Probefläche" : "Composition per plot"}</p>
          <p>
            <span className="art">Centaurea jacea</span> {de ? "Wiesen-Flockenblume" : "brown knapweed"},{" "}
            {de ? "Fließtext in 15 px mit tabellarischen Ziffern" : "body text at 15 px with tabular figures"} 0,62 · 1.024
          </p>
          <p className="probe-s">{de ? "Beschriftung und Hilfetext in 13 px" : "Labels and help text at 13 px"}</p>
          <code>bioclip-2@4b1c2e9 · seed 20261201</code>
        </div>
      </Muster>

      <Muster titel={de ? "Schaltflächen" : "Buttons"}>
        <div className="reihe">
          <Knopf art="haupt" symbol={<Check />}>
            {de ? "Bestätigen" : "Confirm"}
          </Knopf>
          <Knopf art="zweit" symbol={<Plus />}>
            {de ? "Probefläche" : "Plot"}
          </Knopf>
          <Knopf art="leise">{de ? "Überspringen" : "Skip"}</Knopf>
          <Knopf art="gefahr" symbol={<Trash2 />}>
            {de ? "Verwerfen" : "Discard"}
          </Knopf>
          <Knopf art="haupt" laedt>
            {de ? "Wird gespeichert" : "Saving"}
          </Knopf>
          <Knopf art="zweit" disabled>
            {de ? "Gesperrt" : "Disabled"}
          </Knopf>
          <Tooltip text={de ? "Ausschnitt bestimmen" : "Identify region"}>
            <Knopf art="zweit" nurSymbol symbol={<ScanSearch />}>
              {de ? "Ausschnitt bestimmen" : "Identify region"}
            </Knopf>
          </Tooltip>
          <Knopf art="zweit" groesse="klein">
            {de ? "Klein" : "Small"}
          </Knopf>
        </div>
      </Muster>

      <Muster titel={de ? "Felder" : "Fields"}>
        <div className="raster-felder">
          <Textfeld beschriftung={de ? "Name der Erhebung" : "Survey name"} placeholder={de ? "etwa Saum Nord" : "e.g. north margin"} />
          <Textfeld
            beschriftung={de ? "Rasterweite in Metern" : "Grid spacing in metres"}
            defaultValue="-5"
            fehler={de ? "Die Rasterweite muss größer als 0 sein." : "Grid spacing must be greater than 0."}
          />
          <Auswahl
            beschriftung={de ? "Methode" : "Method"}
            hilfe={de ? "Die Methode bestimmt die Hochrechnung." : "The method determines the extrapolation."}
            optionen={[
              { wert: "raster", text: de ? "Systematisches Raster" : "Systematic grid" },
              { wert: "zufall", text: de ? "Zufallsplan" : "Random plan" },
            ]}
          />
          <Datumsfeld beschriftung={de ? "Beginn" : "Start"} defaultValue="2026-06-01" />
          <Textfeld beschriftung={de ? "Gesperrtes Feld" : "Disabled field"} disabled defaultValue="CC-BY-4.0" />
          <Textbereich beschriftung={de ? "Kommentar" : "Comment"} />
          <Kontrollkasten beschriftung={de ? "Vier-Augen-Prüfung" : "Second review"} defaultChecked />
        </div>
      </Muster>

      <Muster titel={de ? "Reiter, Chips und Abzeichen" : "Tabs, chips and badges"}>
        <Reiter
          beschriftung={de ? "Beispielreiter" : "Example tabs"}
          aktiv={reiter}
          wechsel={setzeReiter}
          eintraege={[
            { id: "uebersicht", titel: de ? "Übersicht" : "Overview", inhalt: <p className="reiter-text">{de ? "Inhalt der Übersicht." : "Overview content."}</p> },
            { id: "arten", titel: de ? "Arten" : "Species", zahl: 3, inhalt: <p className="reiter-text">{de ? "Inhalt der Arten." : "Species content."}</p> },
            { id: "struktur", titel: de ? "Struktur" : "Structure", inhalt: <p className="reiter-text">{de ? "Inhalt der Struktur." : "Structure content."}</p> },
          ]}
        />
        <div className="reihe">
          {chip("unsicher", de ? "unsicher" : "uncertain")}
          {chip("draufsicht", de ? "Draufsicht" : "Top-down")}
          {chip("nahaufnahme", de ? "Nahaufnahme" : "Close-up")}
        </div>
        <div className="reihe">
          <Abzeichen>{de ? "neutral" : "neutral"}</Abzeichen>
          <Abzeichen art="erfolg" symbol={<Check aria-hidden="true" />}>
            {de ? "bestätigt" : "confirmed"}
          </Abzeichen>
          <Abzeichen art="unsicher">{de ? "unsicher, zur Prüfung" : "uncertain, for review"}</Abzeichen>
          <Abzeichen art="warnung">{de ? "Hinweis" : "Notice"}</Abzeichen>
          <Abzeichen art="fehler">{de ? "fehlgeschlagen" : "failed"}</Abzeichen>
          <Abzeichen art="hinweis">{de ? "Stichprobe" : "Sample"}</Abzeichen>
          <Abzeichen art="automatisch">{t("app.automatisch")}</Abzeichen>
        </div>
      </Muster>

      <Muster titel={de ? "Statusmeldungen" : "Status messages"}>
        <div className="stapel">
          <Meldung art="hinweis" titel={de ? "Vorwissen aktiv" : "Prior active"}>
            {de ? "Fundmeldungen aus GBIF im Umkreis von 10 km fließen ein." : "Occurrences from GBIF within 10 km are included."}
          </Meldung>
          <Meldung art="erfolg">{t("zustand.erfolg")}</Meldung>
          <Meldung art="warnung" titel={de ? "Außerhalb der üblichen Monate" : "Outside the usual months"}>
            {de ? "Für diese Art gibt es im Juni kaum Nachweise." : "This species is rarely recorded in June."}
          </Meldung>
          <Meldung art="fehler" titel={t("zustand.fehler")} aktion={<Knopf groesse="klein">{t("zustand.erneut")}</Knopf>}>
            {t("fehler.netz")}
          </Meldung>
        </div>
      </Muster>

      <Muster titel={de ? "Zustände" : "States"}>
        <div className="raster-zustaende">
          <LeerZustand
            titel={de ? "Noch keine Fotos" : "No photos yet"}
            text={de ? "Fotos hochladen, um die Auswertung zu beginnen." : "Upload photos to start the analysis."}
            aktion={<Knopf art="haupt">{de ? "Fotos hochladen" : "Upload photos"}</Knopf>}
          />
          <div className="tafel">
            <Skelett zeilen={4} hoehe={14} />
          </div>
          <FehlerZustand fehler={new ApiFehler(0, "netz", null)} erneut={() => undefined} />
          <GpuWartezustand position={3} bereitGegen={gpuBereit} />
        </div>
      </Muster>

      <Muster titel={de ? "Tabelle" : "Table"}>
        <Tabelle
          spalten={spalten}
          zeilen={ZEILEN}
          schluessel={(z) => z.id}
          beschriftung={de ? "Beispieltabelle" : "Example table"}
          start={{ spalte: "fotos", richtung: "descending" }}
          gewaehlt="2"
          hoehe={220}
        />
      </Muster>

      <Muster titel={de ? "Wahrscheinlichkeit, Menge und Intervall" : "Probability, set and interval"}>
        <div className="raster-daten">
          <div className="tafel">
            <Wahrscheinlichkeiten
              beschriftung={de ? "Beispielkandidaten" : "Example candidates"}
              kalibriert
              niveau={0.9}
              kandidaten={[
                { id: "a", wissenschaftlich: "Centaurea jacea", deutsch: de ? "Wiesen-Flockenblume" : "brown knapweed", wahrscheinlichkeit: 0.58, inMenge: true },
                { id: "b", wissenschaftlich: "Centaurea scabiosa", deutsch: de ? "Skabiosen-Flockenblume" : "greater knapweed", wahrscheinlichkeit: 0.27, inMenge: true },
                { id: "c", wissenschaftlich: "Knautia arvensis", deutsch: de ? "Acker-Witwenblume" : "field scabious", wahrscheinlichkeit: 0.09, inMenge: false },
                { id: "d", wissenschaftlich: "Cirsium arvense", deutsch: de ? "Acker-Kratzdistel" : "creeping thistle", wahrscheinlichkeit: 0.03, inMenge: false },
              ]}
            />
          </div>
          <div className="tafel stapel">
            <Intervall
              beschriftung={de ? "Beispieldichte" : "Example density"}
              wert={12.4}
              unten={9.8}
              oben={15.6}
              einheit={de ? "Blüten je m²" : "flowers per m²"}
              skalaMax={20}
            />
            <Regler beschriftung={de ? "Vergleich" : "Comparison"} wert={regler} setze={setzeRegler} anzeige={(w) => `${w} %`} />
          </div>
          <div className="tafel stapel">
            <Zettelstapel
              beschriftung={de ? "Bestimmungen" : "Identifications"}
              zettel={[
                { id: "z2", marke: "conf", wissenschaftlich: "Centaurea jacea", deutsch: de ? "Wiesen-Flockenblume" : "brown knapweed", automatisch: false, wer: "M. Beispiel", wann: "2026-06-14" },
                { id: "z1", marke: "det", wissenschaftlich: "Centaurea jacea", automatisch: true, wer: "BioCLIP 2", wann: "2026-06-12", zusatz: "p = 0,58" },
              ]}
            />
          </div>
        </div>
      </Muster>

      <Muster titel={de ? "Ebenen und Rahmen" : "Layers and frames"}>
        <div className="raster-rahmen">
          <Betrachterrahmen
            beschriftung={t("betrachter.titel")}
            hoehe={300}
            leiste={
              <>
                <Knopf art="leise" groesse="klein" aria-pressed>
                  {de ? "Vergleich" : "Compare"}
                </Knopf>
                <Knopf art="leise" groesse="klein">
                  {de ? "Ausschnitt" : "Region"}
                </Knopf>
              </>
            }
            hinweis={
              <>
                <kbd>V</kbd> {de ? "Vergleich" : "compare"} · <kbd>A</kbd> {de ? "Ausschnitt" : "region"}
              </>
            }
          >
            <Clusterbeispiel />
          </Betrachterrahmen>
          <Ebenenwahl
            ebenen={ebenen}
            aendern={(id, aenderung) => setzeEbenen((alt) => alt.map((e) => (e.id === id ? { ...e, ...aenderung } : e)))}
          />
          <Kartenrahmen beschriftung={de ? "Beispielkarte" : "Example map"} quelle="© GeoBasis-DE / BKG, CC BY 4.0" hoehe={300} grundkarteAus>
            <Kartenbeispiel />
          </Kartenrahmen>
        </div>
      </Muster>

      <Muster titel={de ? "Dialog" : "Dialog"}>
        <div className="reihe">
          <Knopf onClick={() => setzeDialog(true)}>{de ? "Dialog öffnen" : "Open dialog"}</Knopf>
        </div>
        <Dialog
          offen={dialog}
          schliessen={() => setzeDialog(false)}
          titel={de ? "Markierung verwerfen" : "Discard marker"}
          fuss={
            <>
              <Knopf art="leise" onClick={() => setzeDialog(false)}>
                {t("dialog.abbrechen")}
              </Knopf>
              <Knopf art="gefahr" onClick={() => setzeDialog(false)}>
                {de ? "Verwerfen" : "Discard"}
              </Knopf>
            </>
          }
        >
          <p>
            {de
              ? "Die Markierung wird aus der Zählung genommen. Die Änderung steht im Protokoll."
              : "The marker is removed from the count. The change is recorded in the audit log."}
          </p>
        </Dialog>
      </Muster>
    </div>
  );
}
