import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, Download, FileText, FileUp, RotateCcw, Search, Trash2 } from "lucide-react";
import { useId, useRef, useState, type FormEvent } from "react";
import { api, ApiFehler } from "../api/client";
import { Abzeichen, Knopf, Meldung, Textfeld, type AbzeichenArt } from "../components/Grundbausteine";
import { Dialog, Tabelle, type Spalte } from "../components/Struktur";
import { FehlerZustand, fehlerText, LeerZustand, Skelett } from "../components/Zustaende";
import { uebersetzt } from "../foto/Ergebnisse";
import { useSprache, type Schluessel } from "../i18n";

/* Antworten der Schnittstelle zu Berichten. Namen folgen der Schnittstelle. */
export interface Bericht {
  id: string;
  title: string;
  origin: string;
  rights: string;
  file_name: string;
  size_bytes: number;
  status: "WAITING" | "PROCESSING" | "READY" | "FAILED";
  error_code: string | null;
  pages: number | null;
  sections: number;
  embedding_model: string | null;
  created_at: string;
}

interface Treffer {
  section_id: string;
  report_id: string;
  title: string;
  page: number;
  content: string;
  score: number;
  fulltext_rank: number | null;
  vector_rank: number | null;
}

interface Suchergebnis {
  query: string;
  method: "hybrid" | "volltext";
  hits: Treffer[];
}

const STATUS_ART: Record<Bericht["status"], AbzeichenArt> = {
  WAITING: "neutral",
  PROCESSING: "hinweis",
  READY: "erfolg",
  FAILED: "fehler",
};

const FELDER = ["file", "title", "origin", "rights"] as const;
type Feld = (typeof FELDER)[number];

function Hochladen({ projektId }: { projektId: string }) {
  const { t, sprache } = useSprache();
  const client = useQueryClient();
  const datei = useRef<HTMLInputElement>(null);
  const [gewaehlt, setzeGewaehlt] = useState<File | null>(null);
  const [titel, setzeTitel] = useState("");
  const [herkunft, setzeHerkunft] = useState("");
  const [recht, setzeRecht] = useState("");
  const [fehlend, setzeFehlend] = useState<Feld[]>([]);
  const titelId = useId();
  const hochladen = useMutation({
    mutationFn: () => {
      const form = new FormData();
      if (gewaehlt) form.append("file", gewaehlt);
      form.append("title", titel.trim());
      form.append("origin", herkunft.trim());
      form.append("rights", recht.trim());
      return api<Bericht>(`/api/v1/projects/${projektId}/reports`, { methode: "POST", form });
    },
    onSuccess: () => {
      setzeGewaehlt(null);
      setzeTitel("");
      setzeHerkunft("");
      setzeRecht("");
      if (datei.current) datei.current.value = "";
      void client.invalidateQueries({ queryKey: ["projekt", projektId, "berichte"] });
    },
  });
  const serverFelder = hochladen.error instanceof ApiFehler ? hochladen.error.felder : [];
  const felder: string[] = [...fehlend, ...serverFelder];
  const fehltFeld = (feld: Feld) => (felder.includes(feld) ? t("berichte.pflicht") : undefined);
  const senden = (e: FormEvent) => {
    e.preventDefault();
    const werte: Record<Feld, string> = { file: gewaehlt ? gewaehlt.name : "", title: titel, origin: herkunft, rights: recht };
    const leer = FELDER.filter((f) => !werte[f].trim());
    setzeFehlend(leer);
    if (!leer.length) hochladen.mutate();
  };
  // Fehler ohne betroffene Felder betreffen die Datei, etwa kein PDF, zu groß oder schon vorhanden.
  const dateiFehler = hochladen.isError && serverFelder.length === 0 ? hochladen.error : null;
  return (
    <form className="berichte-formular" onSubmit={senden} noValidate aria-labelledby={titelId}>
      <h2 className="titel-klein" id={titelId}>
        {t("berichte.hochladen")}
      </h2>
      <input
        ref={datei}
        type="file"
        accept=".pdf,application/pdf"
        className="nur-vorleser"
        aria-label={t("berichte.datei")}
        aria-invalid={felder.includes("file") || undefined}
        aria-describedby={`${titelId}-datei`}
        onChange={(e) => setzeGewaehlt(e.target.files?.[0] ?? null)}
      />
      <div className="reihe-eng">
        <Knopf symbol={<FileUp aria-hidden="true" />} onClick={() => datei.current?.click()}>
          {t("berichte.dateiWaehlen")}
        </Knopf>
        {felder.includes("file") && !gewaehlt ? (
          <span className="feld-fehler" id={`${titelId}-datei`}>
            <AlertCircle aria-hidden="true" />
            {t("berichte.dateiFehlt")}
          </span>
        ) : (
          <span className="berichte-datei" id={`${titelId}-datei`}>
            {gewaehlt ? gewaehlt.name : t("berichte.keineDatei")}
          </span>
        )}
      </div>
      <div className="berichte-felder">
        <Textfeld
          beschriftung={t("berichte.titel")}
          value={titel}
          onChange={(e) => setzeTitel(e.target.value)}
          fehler={fehltFeld("title")}
          maxLength={300}
        />
        <Textfeld
          beschriftung={t("berichte.herkunft")}
          hilfe={t("berichte.herkunftHilfe")}
          value={herkunft}
          onChange={(e) => setzeHerkunft(e.target.value)}
          fehler={fehltFeld("origin")}
          maxLength={300}
        />
        <Textfeld
          beschriftung={t("berichte.recht")}
          hilfe={t("berichte.rechtHilfe")}
          value={recht}
          onChange={(e) => setzeRecht(e.target.value)}
          fehler={fehltFeld("rights")}
          maxLength={300}
        />
      </div>
      <Knopf art="haupt" type="submit" symbol={<FileUp aria-hidden="true" />} laedt={hochladen.isPending}>
        {t("berichte.hochladenKnopf")}
      </Knopf>
      {dateiFehler && <Meldung art="fehler">{fehlerText(dateiFehler, sprache, t("fehler.unbekannt"))}</Meldung>}
      {hochladen.isSuccess && <Meldung art="erfolg">{t("berichte.hochgeladen")}</Meldung>}
    </form>
  );
}

function Suche({ projektId }: { projektId: string }) {
  const { t, zahl } = useSprache();
  const [eingabe, setzeEingabe] = useState("");
  const [anfrage, setzeAnfrage] = useState("");
  const suche = useQuery({
    queryKey: ["projekt", projektId, "berichte", "suche", anfrage],
    queryFn: () => api<Suchergebnis>(`/api/v1/projects/${projektId}/reports/search?q=${encodeURIComponent(anfrage)}`),
    enabled: Boolean(anfrage),
  });
  const senden = (e: FormEvent) => {
    e.preventDefault();
    setzeAnfrage(eingabe.trim());
  };
  const d = suche.data;
  return (
    <div className="stapel">
      <form className="reihe-formular" onSubmit={senden} role="search">
        <Textfeld
          beschriftung={t("berichte.suche")}
          hilfe={t("berichte.sucheHilfe")}
          type="search"
          value={eingabe}
          onChange={(e) => setzeEingabe(e.target.value)}
          maxLength={300}
        />
        <Knopf type="submit" symbol={<Search aria-hidden="true" />} disabled={!eingabe.trim()}>
          {t("berichte.suchen")}
        </Knopf>
      </form>
      {anfrage &&
        (suche.isPending ? (
          <Skelett zeilen={3} hoehe={20} />
        ) : suche.isError ? (
          <FehlerZustand fehler={suche.error} erneut={() => void suche.refetch()} />
        ) : d && d.hits.length === 0 ? (
          <p className="abschnitt-text">{t("berichte.keineTreffer", { anfrage: d.query })}</p>
        ) : d ? (
          <>
            <p className="ergebnis-fein">{d.method === "hybrid" ? t("berichte.verfahrenHybrid") : t("berichte.verfahrenVolltext")}</p>
            <ol className="berichte-treffer">
              {d.hits.map((h) => (
                <li key={h.section_id}>
                  <div className="berichte-treffer-kopf">
                    <span className="berichte-treffer-titel">{h.title}</span>
                    <span>{t("berichte.seite", { seite: h.page })}</span>
                  </div>
                  <p className="berichte-treffer-text">{h.content}</p>
                  <p className="ergebnis-fein ziffern">
                    {[
                      h.fulltext_rank !== null && t("berichte.rangVolltext", { rang: zahl(h.fulltext_rank) }),
                      h.vector_rank !== null && t("berichte.rangVektor", { rang: zahl(h.vector_rank) }),
                      t("berichte.wert", { wert: zahl(h.score, 4) }),
                    ]
                      .filter(Boolean)
                      .join(", ")}
                  </p>
                </li>
              ))}
            </ol>
          </>
        ) : null)}
    </div>
  );
}

/* Berichte eines Projekts als Quelle der Beschreibung, mit Hochladen, Status, Suche und Löschen. */
export function Berichte({ projektId, darfVerwalten }: { projektId: string; darfVerwalten: boolean }) {
  const { t, sprache, datum, zahl } = useSprache();
  const client = useQueryClient();
  const [loeschen, setzeLoeschen] = useState<Bericht | null>(null);
  const schluessel = ["projekt", projektId, "berichte"];
  const liste = useQuery({
    queryKey: schluessel,
    queryFn: () => api<Bericht[]>(`/api/v1/projects/${projektId}/reports`),
    refetchInterval: (q) => (q.state.data?.some((b) => b.status === "WAITING" || b.status === "PROCESSING") ? 2000 : false),
  });
  const neuLaden = () => void client.invalidateQueries({ queryKey: schluessel });
  const entfernen = useMutation({
    mutationFn: (id: string) => api(`/api/v1/reports/${id}`, { methode: "DELETE" }),
    onSuccess: () => {
      setzeLoeschen(null);
      neuLaden();
    },
  });
  const wiederholen = useMutation({
    mutationFn: (id: string) => api<Bericht>(`/api/v1/reports/${id}/process`, { methode: "POST" }),
    onSuccess: neuLaden,
  });
  const status = (b: Bericht) => (
    <div className="berichte-status">
      <Abzeichen art={STATUS_ART[b.status]}>{t(`berichte.status.${b.status}` as Schluessel)}</Abzeichen>
      {b.status === "FAILED" && (
        <span className="ergebnis-fein">{uebersetzt(t, `berichte.code.${b.error_code ?? ""}`, t("berichte.code.unbekannt"))}</span>
      )}
      {b.status === "READY" && !b.embedding_model && <span className="ergebnis-fein">{t("berichte.nurVolltext")}</span>}
    </div>
  );
  const spalten: Spalte<Bericht>[] = [
    {
      id: "titel",
      titel: t("berichte.titel"),
      wert: (b) => b.title,
      anzeige: (b) => (
        <div className="berichte-titel">
          <span>{b.title}</span>
          <span className="ergebnis-fein">{b.file_name}</span>
        </div>
      ),
    },
    { id: "herkunft", titel: t("berichte.herkunft"), wert: (b) => b.origin },
    { id: "recht", titel: t("berichte.recht"), wert: (b) => b.rights },
    { id: "seiten", titel: t("berichte.seiten"), wert: (b) => b.pages, anzeige: (b) => (b.pages === null ? "" : zahl(b.pages)), zahl: true },
    { id: "abschnitte", titel: t("berichte.abschnitte"), wert: (b) => b.sections, anzeige: (b) => zahl(b.sections), zahl: true },
    { id: "status", titel: t("berichte.statusTitel"), wert: (b) => b.status, anzeige: status },
    { id: "datum", titel: t("berichte.hochgeladenAm"), wert: (b) => b.created_at, anzeige: (b) => datum(b.created_at) },
    {
      id: "aktionen",
      titel: t("berichte.aktionen"),
      sortierbar: false,
      wert: () => null,
      anzeige: (b) => (
        <div className="reihe-eng berichte-aktionen">
          <a className="knopf" data-art="leise" data-groesse="klein" data-nur-symbol="" href={`/api/v1/reports/${b.id}/file`} download={b.file_name}>
            <Download aria-hidden="true" />
            <span className="nur-vorleser">{t("berichte.herunterladen", { titel: b.title })}</span>
          </a>
          {darfVerwalten && b.status === "FAILED" && (
            <Knopf
              art="leise"
              groesse="klein"
              nurSymbol
              symbol={<RotateCcw aria-hidden="true" />}
              laedt={wiederholen.isPending && wiederholen.variables === b.id}
              onClick={() => wiederholen.mutate(b.id)}
            >
              {t("berichte.erneut", { titel: b.title })}
            </Knopf>
          )}
          {darfVerwalten && (
            <Knopf art="leise" groesse="klein" nurSymbol symbol={<Trash2 aria-hidden="true" />} onClick={() => setzeLoeschen(b)}>
              {t("berichte.loeschen", { titel: b.title })}
            </Knopf>
          )}
        </div>
      ),
    },
  ];
  const daten = liste.data ?? [];
  return (
    <div className="berichte">
      <p className="abschnitt-text">{t("berichte.einleitung")}</p>
      {liste.isPending ? (
        <Skelett zeilen={3} hoehe={24} />
      ) : liste.isError ? (
        <FehlerZustand fehler={liste.error} erneut={() => void liste.refetch()} />
      ) : daten.length === 0 ? (
        <LeerZustand
          symbol={<FileText aria-hidden="true" />}
          titel={t("berichte.keine")}
          text={darfVerwalten ? t("berichte.leerLeitung") : t("berichte.leer")}
        />
      ) : (
        <Tabelle spalten={spalten} zeilen={daten} schluessel={(b) => b.id} beschriftung={t("berichte.liste")} stapeln />
      )}
      {wiederholen.isError && <Meldung art="fehler">{fehlerText(wiederholen.error, sprache, t("fehler.unbekannt"))}</Meldung>}
      {daten.some((b) => b.status === "READY") && <Suche projektId={projektId} />}
      {darfVerwalten && <Hochladen projektId={projektId} />}
      <Dialog
        offen={Boolean(loeschen)}
        schliessen={() => setzeLoeschen(null)}
        titel={t("berichte.loeschenTitel")}
        fuss={
          <>
            <Knopf art="leise" onClick={() => setzeLoeschen(null)}>
              {t("aktion.abbrechen")}
            </Knopf>
            <Knopf art="gefahr" laedt={entfernen.isPending} onClick={() => loeschen && entfernen.mutate(loeschen.id)}>
              {t("berichte.loeschenKnopf")}
            </Knopf>
          </>
        }
      >
        <p>{t("berichte.loeschenText", { titel: loeschen?.title ?? "" })}</p>
        {entfernen.isError && <Meldung art="fehler">{fehlerText(entfernen.error, sprache, t("fehler.unbekannt"))}</Meldung>}
      </Dialog>
    </div>
  );
}
