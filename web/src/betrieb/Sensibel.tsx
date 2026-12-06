import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileUp, Trash2 } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { api, ApiFehler } from "../api/client";
import { Artpaar } from "../components/Artname";
import { Auswahl, Knopf, Meldung, Textfeld } from "../components/Grundbausteine";
import { FehlerZustand, fehlerText, Skelett } from "../components/Zustaende";
import { useSprache } from "../i18n";
import { volksname } from "../i18n/artnamen";

/* Antworten der Schnittstelle zur Liste sensibler Taxa. Namen folgen der Schnittstelle. */
interface SensiblesTaxon {
  id: string;
  gbif_key: number | null;
  canonical_name: string;
  name_de: string | null;
  name_en: string | null;
  origin: "hand" | "datei";
  source: string;
  license: string | null;
  note: string | null;
  created_at: string;
}

interface Einlesung {
  added: string[];
  kept: string[];
  unknown: string[];
}

// Offene Datenlizenzen, unter denen eine Liste übernommen werden darf. Wie in der Anwendung.
const LIZENZEN = ["CC0-1.0", "CC-BY-4.0", "dl-de/zero-2-0", "dl-de/by-2-0", "ODC-PDDL-1.0"];

const SCHLUESSEL = ["betrieb", "sensibel"];

function VonHand() {
  const { t, sprache } = useSprache();
  const client = useQueryClient();
  const [eingabe, setzeEingabe] = useState("");
  const [notiz, setzeNotiz] = useState("");
  const [aufgenommen, setzeAufgenommen] = useState<string | null>(null);
  const aufnehmen = useMutation({
    mutationFn: () => {
      const wert = eingabe.trim();
      const body = /^\d+$/.test(wert) ? { gbif_key: Number(wert) } : { name: wert };
      return api<SensiblesTaxon>("/api/v1/admin/sensitive-taxa", { methode: "POST", body: { ...body, note: notiz.trim() || null } });
    },
    onSuccess: (eintrag) => {
      setzeAufgenommen(eintrag.canonical_name);
      setzeEingabe("");
      setzeNotiz("");
      void client.invalidateQueries({ queryKey: SCHLUESSEL });
    },
  });
  const fehler = aufnehmen.error;
  const fehlerMeldung =
    fehler instanceof ApiFehler && fehler.status === 422
      ? t("sensibel.unbekannt")
      : fehler instanceof ApiFehler && fehler.status === 409
        ? t("sensibel.schonDarin")
        : fehlerText(fehler, sprache, t("betrieb.speichernFehler"));
  const senden = (e: FormEvent) => {
    e.preventDefault();
    if (!eingabe.trim()) return;
    setzeAufgenommen(null);
    aufnehmen.mutate();
  };
  return (
    <form className="sensibel-formular" onSubmit={senden} noValidate>
      <h3 className="titel-klein">{t("sensibel.vonHand")}</h3>
      <div className="sensibel-felder">
        <Textfeld
          beschriftung={t("sensibel.taxon")}
          hilfe={t("sensibel.taxonHilfe")}
          value={eingabe}
          onChange={(e) => setzeEingabe(e.target.value)}
          fehler={aufnehmen.isError ? fehlerMeldung : undefined}
          maxLength={300}
        />
        <Textfeld beschriftung={t("sensibel.notiz")} value={notiz} onChange={(e) => setzeNotiz(e.target.value)} maxLength={300} />
      </div>
      <div className="reihe-eng">
        <Knopf art="zweit" type="submit" laedt={aufnehmen.isPending} disabled={!eingabe.trim()}>
          {t("sensibel.aufnehmen")}
        </Knopf>
        {aufgenommen && (
          <span className="sensibel-stand" role="status">
            {t("sensibel.aufgenommen", { name: aufgenommen })}
          </span>
        )}
      </div>
    </form>
  );
}

function AusDatei() {
  const { t, sprache, zahl } = useSprache();
  const client = useQueryClient();
  const datei = useRef<HTMLInputElement>(null);
  const [gewaehlt, setzeGewaehlt] = useState<File | null>(null);
  const [quelle, setzeQuelle] = useState("");
  const [lizenz, setzeLizenz] = useState(LIZENZEN[1] ?? "CC-BY-4.0");
  const einlesen = useMutation({
    mutationFn: () => {
      const form = new FormData();
      if (gewaehlt) form.append("file", gewaehlt);
      form.append("source", quelle.trim());
      form.append("license", lizenz);
      return api<Einlesung>("/api/v1/admin/sensitive-taxa/import", { methode: "POST", form });
    },
    onSuccess: () => {
      setzeGewaehlt(null);
      void client.invalidateQueries({ queryKey: SCHLUESSEL });
    },
  });
  const feld = einlesen.error instanceof ApiFehler ? einlesen.error.felder[0] : undefined;
  const senden = (e: FormEvent) => {
    e.preventDefault();
    if (gewaehlt && quelle.trim()) einlesen.mutate();
  };
  const ergebnis = einlesen.data;
  return (
    <form className="sensibel-formular" onSubmit={senden} noValidate>
      <h3 className="titel-klein">{t("sensibel.ausDatei")}</h3>
      <p className="feld-hilfe">{t("sensibel.dateiHilfe")}</p>
      <input
        ref={datei}
        type="file"
        accept=".json,.csv,application/json,text/csv"
        className="nur-vorleser"
        aria-label={t("sensibel.datei")}
        onChange={(e) => setzeGewaehlt(e.target.files?.[0] ?? null)}
      />
      <div className="reihe-eng">
        <Knopf symbol={<FileUp aria-hidden="true" />} onClick={() => datei.current?.click()}>
          {t("sensibel.dateiWaehlen")}
        </Knopf>
        <span className="sensibel-stand">{gewaehlt ? gewaehlt.name : t("sensibel.keineDatei")}</span>
      </div>
      <div className="sensibel-felder">
        <Textfeld
          beschriftung={t("sensibel.quelle")}
          hilfe={t("sensibel.quelleHilfe")}
          value={quelle}
          onChange={(e) => setzeQuelle(e.target.value)}
          fehler={feld === "source" ? t("sensibel.quelleFehlt") : undefined}
          maxLength={300}
        />
        <Auswahl
          beschriftung={t("sensibel.lizenz")}
          value={lizenz}
          onChange={(e) => setzeLizenz(e.target.value)}
          optionen={LIZENZEN.map((w) => ({ wert: w, text: w }))}
          fehler={feld === "license" ? t("sensibel.lizenzNichtOffen") : undefined}
        />
      </div>
      <Knopf art="zweit" type="submit" laedt={einlesen.isPending} disabled={!gewaehlt || !quelle.trim()}>
        {t("sensibel.uebernehmen")}
      </Knopf>
      {einlesen.isError && !feld?.match(/^(source|license)$/) && (
        <Meldung art="fehler">{feld === "file" ? t("sensibel.dateiUnlesbar") : fehlerText(einlesen.error, sprache, t("betrieb.speichernFehler"))}</Meldung>
      )}
      {ergebnis && (
        <Meldung art={ergebnis.unknown.length ? "hinweis" : "erfolg"} titel={t("sensibel.ergebnis", { neu: zahl(ergebnis.added.length), schon: zahl(ergebnis.kept.length) })}>
          {ergebnis.unknown.length > 0 && t("sensibel.ergebnisUnbekannt", { namen: ergebnis.unknown.join(", ") })}
        </Meldung>
      )}
    </form>
  );
}

/* Liste sensibler Taxa der Instanz mit Aufnahme von Hand und aus einer Datei. */
export function SensibleTaxa() {
  const { t, sprache, datum } = useSprache();
  const client = useQueryClient();
  const liste = useQuery({ queryKey: SCHLUESSEL, queryFn: () => api<SensiblesTaxon[]>("/api/v1/admin/sensitive-taxa") });
  const entfernen = useMutation({
    mutationFn: (id: string) => api(`/api/v1/admin/sensitive-taxa/${id}`, { methode: "DELETE" }),
    onSuccess: () => void client.invalidateQueries({ queryKey: SCHLUESSEL }),
  });
  return (
    <div className="sensibel">
      {liste.isPending ? (
        <Skelett zeilen={3} hoehe={24} />
      ) : liste.isError ? (
        <FehlerZustand fehler={liste.error} erneut={() => void liste.refetch()} />
      ) : liste.data.length === 0 ? (
        <p className="abschnitt-text">{t("sensibel.leer")}</p>
      ) : (
        <div className="tabelle-rahmen">
          <table className="tabelle" data-stapeln="">
            <thead>
              <tr>
                <th scope="col">{t("arten.taxon")}</th>
                <th scope="col">{t("sensibel.herkunft")}</th>
                <th scope="col">{t("sensibel.notiz")}</th>
                <th scope="col">{t("sensibel.seit")}</th>
                <th scope="col">
                  <span className="nur-vorleser">{t("sensibel.aktion")}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {liste.data.map((e) => (
                <tr key={e.id}>
                  <td data-titel={t("arten.taxon")}>
                    <Artpaar wissenschaftlich={e.canonical_name} volksname={volksname(e, sprache)} />
                  </td>
                  <td data-titel={t("sensibel.herkunft")}>
                    {e.origin === "hand"
                      ? t("sensibel.herkunftHand")
                      : t("sensibel.herkunftDatei", { quelle: e.source, lizenz: e.license ?? "" })}
                  </td>
                  <td data-titel={t("sensibel.notiz")}>{e.note ?? ""}</td>
                  <td data-titel={t("sensibel.seit")}>{datum(e.created_at)}</td>
                  <td>
                    <Knopf
                      art="leise"
                      groesse="klein"
                      nurSymbol
                      symbol={<Trash2 aria-hidden="true" />}
                      laedt={entfernen.isPending && entfernen.variables === e.id}
                      onClick={() => entfernen.mutate(e.id)}
                    >
                      {t("sensibel.entfernen", { name: e.canonical_name })}
                    </Knopf>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {entfernen.isError && <Meldung art="fehler">{fehlerText(entfernen.error, sprache, t("betrieb.speichernFehler"))}</Meldung>}
      <div className="sensibel-eingaben">
        <VonHand />
        <AusDatei />
      </div>
    </div>
  );
}

