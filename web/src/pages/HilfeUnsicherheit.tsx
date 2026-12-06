import { Intervall, Wahrscheinlichkeiten } from "../components/Daten";
import { useSprache } from "../i18n";
import { useBrotkrumen } from "../shell/Pfad";

/*
 * Erklärt, wie Feldblick Unsicherheit ausweist. Die Seite ist Lesestoff, deshalb stehen die
 * Texte hier je Sprache zusammen und nicht einzeln im Katalog.
 */

interface Abschnitt {
  id: string;
  titel: string;
  absaetze: string[];
}

const INHALT: Record<"de" | "en", { titel: string; einleitung: string; abschnitte: Abschnitt[]; beispiel: string; beispielText: string }> = {
  de: {
    titel: "Wie Feldblick Unsicherheit zeigt",
    einleitung:
      "Jedes Ergebnis in Feldblick ist automatisch erstellt, bis eine Fachperson es prüft. Diese Seite erklärt, wie Wahrscheinlichkeiten, Vorhersagemengen und Intervalle zu lesen sind und wann ein Ergebnis zur Prüfung vorgelegt wird.",
    beispiel: "Beispiel",
    beispielText: "Die Werte in diesem Beispiel sind erfunden und dienen nur der Erklärung.",
    abschnitte: [
      {
        id: "wahrscheinlichkeit",
        titel: "Kalibrierte Wahrscheinlichkeit",
        absaetze: [
          "Das Modell liefert für jede Art auf der Kandidatenliste einen Wert. Eine Temperatur, die auf dem Kalibrierteil eines Prüfsatzes bestimmt wird, macht daraus Wahrscheinlichkeiten. Kalibriert heißt, dass von allen Fotos mit 70 Prozent für eine Art ungefähr 70 Prozent diese Art zeigen.",
          "Solange keine Kalibrierung übernommen ist, steht neben der Liste „nicht kalibriert“. Die Werte sind dann Modellwerte und keine verlässlichen Wahrscheinlichkeiten.",
        ],
      },
      {
        id: "menge",
        titel: "Vorhersagemenge",
        absaetze: [
          "Die Vorhersagemenge ist die markierte Gruppe von Arten oben in der Liste. Bei einem Niveau von 90 Prozent enthält sie die richtige Art in mindestens 90 von 100 Fällen, gemessen auf Fotos, die dem Kalibrierteil ähneln. Diese Zusage gilt im Mittel über viele Fotos, nicht für jedes einzelne.",
          "Kalibriert nimmt die Menge jede Art auf, deren Wahrscheinlichkeit eine feste Grenze erreicht. Die Grenze stammt aus dem Kalibrierteil, sie ist so gewählt, dass die richtige Art sie dort im verlangten Anteil erreicht. Weil Feldblick immer mindestens die beste Art zeigt, liegt die Abdeckung bei einem guten Modell über dem Niveau.",
          "Eine Menge mit einer Art bedeutet hohe Sicherheit. Eine große Menge bedeutet, dass das Foto mehrere ähnliche Arten zulässt. Feldblick legt solche Fälle zur Prüfung vor.",
          "Ohne Kalibrierung enthält die Menge die wahrscheinlichsten Arten, solange ihre Summe das Niveau nicht übersteigt, mindestens aber die beste. Eine Zusage zur Abdeckung gibt es dann nicht.",
        ],
      },
      {
        id: "rang",
        titel: "Vorschlag auf Gattung oder Familie",
        absaetze: [
          "Verteilt sich die Wahrscheinlichkeit auf mehrere Arten derselben Gattung oder Familie, schlägt Feldblick zusätzlich den höheren Rang vor. Eine sichere Gattung ist oft nützlicher als eine unsichere Art.",
        ],
      },
      {
        id: "vorwissen",
        titel: "Vorwissen aus Fundmeldungen",
        absaetze: [
          "Auf Wunsch fließen Fundmeldungen aus GBIF im Umkreis des Fotos und im Aufnahmemonat ein. Dafür verlässt nur eine Rasterzelle von einigen Kilometern Kantenlänge das System, nie das Foto und nie der genaue Ort.",
          "Das Gewicht des Vorwissens wird auf dem Kalibrierteil bestimmt. Die Ansicht zeigt das Ergebnis mit und ohne Vorwissen nebeneinander, damit der Einfluss sichtbar bleibt. Fehlende Fundmeldungen beweisen nicht, dass eine Art fehlt.",
        ],
      },
      {
        id: "pruefung",
        titel: "Unsicher, zur Prüfung",
        absaetze: [
          "Ein Ergebnis kommt in die Prüfliste, wenn die Vorhersagemenge groß ist, die höchste Wahrscheinlichkeit gering ist, das Vorwissen widerspricht, eine Art einen Schutzhinweis trägt oder das Foto in die Zufallsstichprobe fällt. Die Stichprobe sorgt dafür, dass auch sichere Ergebnisse regelmäßig geprüft werden.",
          "Geprüfte Ergebnisse tragen einen Bestimmungszettel mit durchgezogenem Rand. Automatische Ergebnisse haben einen gestrichelten Rand.",
        ],
      },
      {
        id: "intervall",
        titel: "Zählungen und Dichten mit Intervall",
        absaetze: [
          "Jede Markierung hat eine Wahrscheinlichkeit, ein echtes Objekt zu zeigen. Die Zahl der Objekte ist deshalb ein Erwartungswert mit Intervall. Das Intervall zu 90 Prozent enthält die wahre Zahl in 90 von 100 Fällen, sofern die Wahrscheinlichkeiten stimmen.",
          "Verdeckte und übersehene Objekte fehlen in jeder Zählung. Dichten entstehen nur, wenn die Fläche bekannt ist, durch einen Rahmen im Bild oder eine Probefläche in der Draufsicht. Die Annahmen stehen jeweils aufklappbar unter der Dichte.",
        ],
      },
      {
        id: "struktur",
        titel: "Strukturkarten zeigen keine Arten",
        absaetze: [
          "Die Strukturanalyse gruppiert Bildbereiche nach Merkmalen eines Bildmodells. Farben in der Clusterkarte stehen für Gruppen ähnlicher Bildbereiche, nicht für Arten. Der Kennwert der Bildstruktur beschreibt die Vielfalt dieser Gruppen und ist kein Maß für Artenvielfalt.",
        ],
      },
      {
        id: "angaben",
        titel: "Angaben aus fremden Quellen",
        absaetze: [
          "Schutzstatus, Gefährdung, Landbedeckung und Schutzgebiete stammen aus den genannten Quellen und stehen deshalb immer mit „laut …“. Jede Quelle erscheint unter Belege mit Zitierweise, Lizenz und Abrufzeit.",
        ],
      },
    ],
  },
  en: {
    titel: "How Feldblick shows uncertainty",
    einleitung:
      "Every result in Feldblick is automatic until an expert reviews it. This page explains how to read probabilities, prediction sets and intervals, and when a result goes to review.",
    beispiel: "Example",
    beispielText: "The values in this example are made up and serve only as an explanation.",
    abschnitte: [
      {
        id: "wahrscheinlichkeit",
        titel: "Calibrated probability",
        absaetze: [
          "The model gives a score for every species on the candidate list. A temperature, fitted on the calibration part of a test set, turns these scores into probabilities. Calibrated means that among all photos with 70 percent for a species, about 70 percent show that species.",
          "As long as no calibration has been adopted, the list says “not calibrated”. The values are then model scores and not reliable probabilities.",
        ],
      },
      {
        id: "menge",
        titel: "Prediction set",
        absaetze: [
          "The prediction set is the highlighted group of species at the top of the list. At a level of 90 percent it contains the correct species in at least 90 out of 100 cases, measured on photos similar to the calibration part. This guarantee holds on average over many photos, not for every single one.",
          "With calibration the set holds every species whose probability reaches a fixed limit. The limit comes from the calibration part, chosen so that the correct species reaches it there in the required share. Because Feldblick always shows at least the best species, coverage lies above the level for a good model.",
          "A set with one species means high certainty. A large set means the photo is consistent with several similar species. Feldblick sends such cases to review.",
          "Without calibration the set holds the most likely species as long as their sum stays at or below the level, and at least the best one. There is no coverage guarantee in that case.",
        ],
      },
      {
        id: "rang",
        titel: "Suggestion at genus or family level",
        absaetze: [
          "When the probability is spread over several species of the same genus or family, Feldblick also suggests the higher rank. A certain genus is often more useful than an uncertain species.",
        ],
      },
      {
        id: "vorwissen",
        titel: "Prior knowledge from occurrence records",
        absaetze: [
          "If enabled, occurrence records from GBIF around the photo and in the month of capture are taken into account. Only a grid cell several kilometres wide leaves the system for this, never the photo and never the exact location.",
          "The weight of the prior is fitted on the calibration part. The view shows the result with and without the prior side by side so that its influence stays visible. Missing records do not prove that a species is absent.",
        ],
      },
      {
        id: "pruefung",
        titel: "Uncertain, for review",
        absaetze: [
          "A result enters the review list when the prediction set is large, the highest probability is low, the prior disagrees, a species carries a protection note or the photo falls into the random sample. The sample makes sure that certain results are reviewed regularly as well.",
          "Reviewed results carry a determination label with a solid border. Automatic results have a dashed border.",
        ],
      },
      {
        id: "intervall",
        titel: "Counts and densities with intervals",
        absaetze: [
          "Every marking has a probability of showing a real object. The number of objects is therefore an expected value with an interval. The 90 percent interval contains the true number in 90 out of 100 cases, provided the probabilities are correct.",
          "Hidden and missed objects are absent from every count. Densities exist only when the area is known, through a frame in the image or a plot seen from above. The assumptions can be expanded below each density.",
        ],
      },
      {
        id: "struktur",
        titel: "Structure maps do not show species",
        absaetze: [
          "The structure analysis groups image regions by features of an image model. Colours in the cluster map stand for groups of similar image regions, not for species. The image structure index describes the variety of these groups and is not a measure of species diversity.",
        ],
      },
      {
        id: "angaben",
        titel: "Information from other sources",
        absaetze: [
          "Protection status, threat, land cover and protected areas come from the named sources and therefore always appear as “according to …”. Every source is listed under Evidence with citation, licence and retrieval time.",
        ],
      },
    ],
  },
};

export function HilfeUnsicherheit() {
  const { sprache, t } = useSprache();
  const inhalt = INHALT[sprache];
  useBrotkrumen([{ text: t("hilfe.titel") }, { text: inhalt.titel }]);
  return (
    <div className="seite lesen">
      <article className="lesetext">
        <h1>{inhalt.titel}</h1>
        <p className="lesetext-einleitung">{inhalt.einleitung}</p>
        <nav aria-label={t("hilfe.inhalt")} className="lesetext-inhalt">
          <ol>
            {inhalt.abschnitte.map((a) => (
              <li key={a.id}>
                <a href={`#${a.id}`}>{a.titel}</a>
              </li>
            ))}
          </ol>
        </nav>
        {inhalt.abschnitte.map((a) => (
          <section key={a.id} id={a.id} aria-labelledby={`${a.id}-titel`}>
            <h2 id={`${a.id}-titel`}>{a.titel}</h2>
            {a.absaetze.map((text, i) => (
              <p key={i}>{text}</p>
            ))}
            {a.id === "menge" && (
              <figure className="lesetext-beispiel">
                <figcaption>
                  {inhalt.beispiel}. {inhalt.beispielText}
                </figcaption>
                <Wahrscheinlichkeiten
                  beschriftung={inhalt.beispiel}
                  kalibriert
                  niveau={0.9}
                  kandidaten={[
                    { id: "1", wissenschaftlich: "Myosotis arvensis", deutsch: sprache === "de" ? "Acker-Vergissmeinnicht" : "Field forget-me-not", wahrscheinlichkeit: 0.62, inMenge: true },
                    { id: "2", wissenschaftlich: "Myosotis sylvatica", deutsch: sprache === "de" ? "Wald-Vergissmeinnicht" : "Wood forget-me-not", wahrscheinlichkeit: 0.27, inMenge: true },
                    { id: "3", wissenschaftlich: "Myosotis scorpioides", deutsch: sprache === "de" ? "Sumpf-Vergissmeinnicht" : "Water forget-me-not", wahrscheinlichkeit: 0.06, inMenge: false },
                    { id: "4", wissenschaftlich: "Veronica chamaedrys", deutsch: sprache === "de" ? "Gamander-Ehrenpreis" : "Germander speedwell", wahrscheinlichkeit: 0.03, inMenge: false },
                  ]}
                />
              </figure>
            )}
            {a.id === "intervall" && (
              <figure className="lesetext-beispiel">
                <figcaption>
                  {inhalt.beispiel}. {inhalt.beispielText}
                </figcaption>
                <Intervall wert={14.2} unten={11} oben={17} niveau={0.9} beschriftung={inhalt.beispiel} />
              </figure>
            )}
          </section>
        ))}
      </article>
    </div>
  );
}
