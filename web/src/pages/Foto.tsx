import { useMutation, useQueries, useQuery, useQueryClient, type UseQueryResult } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { Link, useParams } from "react-router";
import { api } from "../api/client";
import type { Zettel } from "../components/Bestimmungszettel";
import { Artpaar } from "../components/Artname";
import { Ebenenwahl, Wert, type Ebene } from "../components/Daten";
import { pruefSymbol } from "../begutachtung/Gruende";
import { istUnsicher, pruefSchluessel } from "../begutachtung/typen";
import { Abzeichen, Knopf, Meldung } from "../components/Grundbausteine";
import { Reiter } from "../components/Struktur";
import { FehlerZustand, fehlerText, Skelett } from "../components/Zustaende";
import { Bildbetrachter, type Markenschicht, type Vergleich } from "../foto/Bildbetrachter";
import { useAnalyseAnsage } from "../foto/ansage";
import { useClustername } from "../foto/Clusterbenennung";
import { beispielSchicht, markierungsSchichten, RAHMEN_EBENEN, START_EBENEN, strukturSchichten, type Ebenenstand } from "../foto/schichten";
import {
  Abfragegebiet,
  Arten,
  BelegDialog,
  Belege,
  juengster,
  KontextAnsicht,
  StrukturAnsicht,
  Uebersicht,
  Verlauf,
  Zaehlungen,
} from "../foto/Ergebnisse";
import {
  offen,
  type ArtErgebnis,
  type Auftrag,
  type Beleg,
  type FotoDaten,
  type Kandidatenliste,
  type KontextAntwort,
  type Markierung,
  type Region,
  type Struktur,
  type Zaehlung,
} from "../foto/typen";
import { MAX_BEISPIELE, Vorlagen } from "../foto/Vorlagen";
import { useSprache, type Schluessel } from "../i18n";
import { datenfarbe } from "../karte/farben";
import { useBrotkrumen } from "../shell/Pfad";
import type { Erhebung } from "./Projekt";
import type { Projekt } from "./Projekte";
import { volksname } from "../i18n/artnamen";

/*
 * Foto mit Ergebnissen. Links der Betrachter mit Schichten, rechts die Reiter. Solange Aufträge
 * zum Foto offen sind, fragt die Seite alle zwei Sekunden nach. Endet ein Auftrag, lädt sie die
 * Ergebnisse neu. Jeder Reiter hat reservierten Raum, damit eintreffende Ergebnisse nichts verschieben.
 */

// Objektsätze aus Vorlagen nach Beispielen beginnen mit diesem Präfix.
const VORLAGE = "vorlage:";
const REITER = ["uebersicht", "arten", "zaehlung", "struktur", "kontext", "belege", "verlauf"] as const;
// Name des Modells, unter dem der Analyse-Simulator seine Ergebnisse meldet.
const SIMULATOR = "feldblick-simulator";
type ReiterId = (typeof REITER)[number];

interface Pruefung {
  id: string;
  target: string;
  target_id: string;
  action: string;
  after: { status?: string; final_rank?: string | null; name?: string | null } & Record<string, unknown>;
  comment: string;
  status: string;
  created_at: string;
}

/* Fasst die Markierungen aller Vorlagen zusammen. Das Ergebnis bleibt gleich, solange sich die Daten nicht ändern. */
function verbinden(ergebnisse: UseQueryResult<Markierung[]>[]): Markierung[] {
  return ergebnisse.flatMap((q) => q.data ?? []);
}

function useFotoDaten(fotoId: string) {
  const foto = useQuery({
    queryKey: ["foto", fotoId],
    queryFn: () => api<FotoDaten>(`/api/v1/photos/${fotoId}`),
  });
  const projektId = foto.data?.project_id;
  const auftraege = useQuery({
    queryKey: ["foto", fotoId, "auftraege"],
    queryFn: () => api<Auftrag[]>(`/api/v1/projects/${projektId}/jobs?photo_id=${fotoId}&limit=200`),
    enabled: Boolean(projektId),
    refetchInterval: (q) =>
      q.state.data?.some(offen) || foto.data?.status === "UPLOADED" || foto.data?.status === "PROCESSING" ? 2000 : false,
  });
  const arten = useQuery({
    queryKey: ["foto", fotoId, "arten"],
    queryFn: () => api<ArtErgebnis[]>(`/api/v1/photos/${fotoId}/species`),
  });
  const struktur = useQuery({
    queryKey: ["foto", fotoId, "struktur"],
    queryFn: () => api<Struktur[]>(`/api/v1/photos/${fotoId}/structure`),
  });
  const zaehlungen = useQuery({
    queryKey: ["foto", fotoId, "zaehlungen"],
    queryFn: () => api<Zaehlung[]>(`/api/v1/photos/${fotoId}/counts`),
  });
  const markierungen = useQuery({
    queryKey: ["foto", fotoId, "markierungen"],
    queryFn: () => api<Markierung[]>(`/api/v1/photos/${fotoId}/detections`),
  });
  // Zählungen nach Vorlagen haben je Vorlage einen eigenen Objektsatz mit eigenen Markierungen.
  const vorlagenSaetze = [
    ...new Set((zaehlungen.data ?? []).map((z) => z.object_set).filter((satz) => satz.startsWith(VORLAGE))),
  ];
  const vorlagenMarkierungen = useQueries({
    queries: vorlagenSaetze.map((satz) => ({
      queryKey: ["foto", fotoId, "markierungen", satz],
      queryFn: () => api<Markierung[]>(`/api/v1/photos/${fotoId}/detections?object_set=${encodeURIComponent(satz)}`),
    })),
    combine: verbinden,
  });
  const kontext = useQuery({
    queryKey: ["foto", fotoId, "kontext"],
    queryFn: () => api<KontextAntwort>(`/api/v1/photos/${fotoId}/context`),
    refetchInterval: (q) => (q.state.data?.open_job ? 2000 : false),
  });
  const belege = useQuery({
    queryKey: ["foto", fotoId, "belege"],
    queryFn: () => api<Beleg[]>(`/api/v1/photos/${fotoId}/evidence`),
  });
  const pruefungen = useQuery({
    queryKey: ["foto", fotoId, "pruefungen"],
    queryFn: () => api<Pruefung[]>(`/api/v1/photos/${fotoId}/reviews`),
  });
  const alleMarkierungen = useMemo(
    () => (markierungen.data ? [...markierungen.data, ...vorlagenMarkierungen] : undefined),
    [markierungen.data, vorlagenMarkierungen],
  );
  return { foto, auftraege, arten, struktur, zaehlungen, markierungen, alleMarkierungen, kontext, belege, pruefungen };
}

/* Lädt Ergebnisse neu, sobald ein Auftrag zum Foto endet. */
function useNachAuftraegen(fotoId: string, auftraege: Auftrag[] | undefined) {
  const client = useQueryClient();
  const vorher = useRef<Set<string> | null>(null);
  useEffect(() => {
    if (!auftraege) return;
    const jetzt = new Set(auftraege.filter(offen).map((a) => a.job_id));
    const alt = vorher.current;
    vorher.current = jetzt;
    if (!alt) return;
    const beendet = [...alt].some((id) => !jetzt.has(id));
    const neu = [...jetzt].some((id) => !alt.has(id));
    if (beendet || neu) {
      void client.invalidateQueries({
        predicate: (q) => q.queryKey[0] === "foto" && q.queryKey[1] === fotoId && q.queryKey[2] !== "auftraege",
      });
    }
  }, [auftraege, client, fotoId]);
}

export function Foto() {
  const { fotoId = "" } = useParams();
  const { t, sprache, zahl, prozent } = useSprache();
  const client = useQueryClient();
  const daten = useFotoDaten(fotoId);
  const foto = daten.foto.data;
  const [reiter, setzeReiter] = useState<ReiterId>("uebersicht");
  const [vergleich, setzeVergleich] = useState<Vergleich>({ schicht: null, anteil: 0.5 });
  const [auswahl, setzeAuswahl] = useState(false);
  // Beispiele einer neuen Vorlage, solange sie nicht gespeichert ist. Die Auswahl im Betrachter
  // dient dann dem Markieren der Beispiele statt der Artbestimmung.
  const [beispiele, setzeBeispiele] = useState<Region[]>([]);
  const [beispielModus, setzeBeispielModus] = useState(false);
  const [gewaehlt, setzeGewaehlt] = useState<string | null>(null);
  const [beleg, setzeBeleg] = useState<string | null>(null);
  const [gewaehlteEbenen, setzeEbenen] = useState<Ebenenstand>(START_EBENEN);
  // Rahmen der Erkennung verdecken viel vom Foto. Ohne eigene Wahl zeigt sie nur der Reiter Zählung.
  const [beruehrt, setzeBeruehrt] = useState<ReadonlySet<string>>(new Set());
  // Die Karte unter dem Foto erscheint nur, wenn dort Platz ist. Sonst zeigt sie der Reiter Arten.
  const [karteUnterFoto, setzeKarteUnterFoto] = useState(false);
  const umkreisMessen = useCallback((element: HTMLElement | null) => {
    if (!element || typeof ResizeObserver === "undefined") return;
    const messen = () => setzeKarteUnterFoto(element.clientHeight > 200);
    messen();
    const beobachter = new ResizeObserver(messen);
    beobachter.observe(element);
    return () => {
      beobachter.disconnect();
      setzeKarteUnterFoto(false);
    };
  }, []);

  useNachAuftraegen(fotoId, daten.auftraege.data);
  const ansage = useAnalyseAnsage(daten.auftraege.data);

  const erhebung = useQuery({
    queryKey: ["erhebung", foto?.survey_id],
    queryFn: () => api<Erhebung>(`/api/v1/surveys/${foto?.survey_id}`),
    enabled: Boolean(foto?.survey_id),
  });
  const projekt = useQuery({
    queryKey: ["projekt", foto?.project_id],
    queryFn: () => api<Projekt>(`/api/v1/projects/${foto?.project_id}`),
    enabled: Boolean(foto?.project_id),
  });
  // Gruppen von Markierungen, deren Rahmen sich mit einer eigenen Liste bestimmen lässt. Für Gruppen
  // der Standardliste, etwa Blüten, genügt der frei gezogene Ausschnitt.
  const listen = useQuery({
    queryKey: ["kandidatenlisten"],
    queryFn: () => api<Kandidatenliste[]>("/api/v1/candidate-lists"),
    staleTime: 300_000,
  });
  const bestimmbar = useMemo(
    () => new Set((listen.data ?? []).flatMap((l) => (l.default ? [] : l.detection_groups))),
    [listen.data],
  );
  const geschwister = useQuery({
    queryKey: ["erhebung", foto?.survey_id, "fotos"],
    queryFn: () => api<FotoDaten[]>(`/api/v1/projects/${foto?.project_id}/photos?survey_id=${foto?.survey_id}&limit=500`),
    enabled: Boolean(foto?.survey_id && foto?.project_id),
  });
  useBrotkrumen([
    ...(projekt.data ? [{ text: projekt.data.name, ziel: `/projekte/${projekt.data.id}` }] : []),
    ...(erhebung.data ? [{ text: erhebung.data.name, ziel: `/erhebungen/${erhebung.data.id}` }] : []),
    ...(foto ? [{ text: foto.file_name }] : []),
  ]);

  const anfordern = useMutation({
    mutationFn: ({ art, body }: { art: "species" | "structure" | "counts" | "context"; body?: { region?: Region; detection_id?: string } }) =>
      api<{ job_id: string }>(`/api/v1/photos/${fotoId}/${art}`, { methode: "POST", body: body ?? {} }),
    onSuccess: (antwort, { art, body }) => {
      /* Das Ergebnis eines Ausschnitts wird gewählt, sobald es eintrifft. */
      if (art === "species" && body) setzeGewaehlt(`auftrag:${antwort.job_id}`);
      void client.invalidateQueries({ queryKey: ["foto", fotoId] });
    },
  });
  const gewaehltId = gewaehlt?.startsWith("auftrag:")
    ? (daten.arten.data?.find((e) => e.job_id === gewaehlt.slice(8))?.id ?? null)
    : gewaehlt;

  const ebenen = useMemo<Ebenenstand>(() => {
    const stand = { ...gewaehlteEbenen };
    for (const id of RAHMEN_EBENEN)
      if (!beruehrt.has(id)) stand[id] = { deckkraft: stand[id]?.deckkraft ?? 1, sichtbar: reiter === "zaehlung" };
    return stand;
  }, [gewaehlteEbenen, beruehrt, reiter]);
  const aktuelleStruktur = daten.struktur.data?.find((s) => s.current) ?? daten.struktur.data?.[0];
  const clustername = useClustername();
  const schichten = useMemo(
    () => strukturSchichten(aktuelleStruktur, ebenen, t, clustername),
    [aktuelleStruktur, ebenen, t, clustername],
  );

  const marken = useMemo<Markenschicht[]>(() => {
    const titel = (m: Markierung) =>
      `${m.label_text[sprache]}${m.probability !== null ? `, ${prozent(m.probability)}` : ""}`;
    const liste = markierungsSchichten(daten.alleMarkierungen ?? [], ebenen, titel, t);
    const stand = (id: string) => ebenen[id] ?? { sichtbar: true, deckkraft: 1 };
    const ausschnitte = (daten.arten.data ?? []).flatMap((e) => (e.region ? [{ ...e, region: e.region }] : []));
    if (ausschnitte.length)
      liste.push({
        id: "ausschnitte",
        name: t("foto.schicht.ausschnitte"),
        ...stand("ausschnitte"),
        marken: ausschnitte.map((a) => ({
          id: a.id,
          box: [a.region.x0, a.region.y0, a.region.x1, a.region.y1] as [number, number, number, number],
          farbe: a.id === gewaehltId ? datenfarbe("daten-1") : "#ffffff",
          titel: `${a.top?.canonical_name ?? ""} ${a.top_probability !== null ? prozent(a.top_probability) : ""}${a.calibrated ? "" : ` ${t("wahrscheinlichkeit.modellwertKurz")}`}`,
          gestrichelt: true,
        })),
      });
    if (beispiele.length) liste.push(beispielSchicht(beispiele, t));
    return liste;
  }, [daten.alleMarkierungen, daten.arten.data, ebenen, gewaehltId, prozent, sprache, t, beispiele]);

  const ebenenwahl: Ebene[] = [
    ...schichten.map((s) => ({ id: s.id, name: s.name, sichtbar: s.sichtbar, deckkraft: s.deckkraft })),
    ...marken.map((m) => ({ id: m.id, name: m.name, sichtbar: m.sichtbar, deckkraft: m.deckkraft })),
  ];
  const aendern = (id: string, aenderung: Partial<{ sichtbar: boolean; deckkraft: number }>) => {
    setzeBeruehrt((alt) => new Set(alt).add(id));
    setzeEbenen((alt) => ({ ...alt, [id]: { ...(ebenen[id] ?? { sichtbar: true, deckkraft: 1 }), ...aenderung } }));
  };
  const umschalten = (id: string) => aendern(id, { sichtbar: !(ebenen[id]?.sichtbar ?? false) });

  const zettel = useMemo<Zettel[]>(() => {
    const liste = (daten.pruefungen.data ?? [])
      .filter((p) => p.target === "SPECIES" && p.after?.name)
      .map<Zettel>((p) => ({
        id: p.id,
        marke: p.action === "bestaetigen" ? "conf" : "rev",
        wissenschaftlich: String(p.after.name),
        deutsch: null,
        rang: p.after.final_rank && p.after.final_rank !== "SPECIES" ? p.after.final_rank : null,
        automatisch: false,
        wer: t("zettel.fachperson"),
        wann: p.created_at,
        zusatz: p.comment || null,
      }));
    const ganzes = daten.arten.data?.find((e) => !e.region);
    if (ganzes?.top) {
      liste.push({
        id: ganzes.id,
        marke: "det",
        wissenschaftlich: ganzes.top.canonical_name,
        deutsch: volksname(ganzes.top, sprache),
        automatisch: true,
        wer: ganzes.model,
        wann: ganzes.created_at,
      });
    }
    return liste.sort((a, b) => b.wann.localeCompare(a.wann));
  }, [daten.pruefungen.data, daten.arten.data, sprache, t]);

  if (daten.foto.isPending) {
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

  const auftraege = daten.auftraege.data;
  const liste = geschwister.data ?? [];
  const index = liste.findIndex((f) => f.id === foto.id);
  const voriges = index > 0 ? liste[index - 1] : undefined;
  const naechstes = index >= 0 && index < liste.length - 1 ? liste[index + 1] : undefined;
  const ganzes = daten.arten.data?.find((e) => !e.region);
  const bildAllein =
    ganzes?.prior.used && ganzes.top && ganzes.without_prior?.top && ganzes.without_prior.top.taxon_key !== ganzes.top.taxon_key
      ? ganzes.without_prior
      : null;
  const offeneAnzahl = (auftraege ?? []).filter(offen).length;
  const kartenErgebnis = daten.arten.data?.find((e) => e.id === gewaehltId && e.prior.cell) ?? ganzes;

  const reiterInhalt = {
    uebersicht: <Uebersicht foto={foto} auftrag={juengster(auftraege, ["capture_kind"])} belegZeigen={setzeBeleg} />,
    arten: (
      <Arten
        ergebnisse={daten.arten.data}
        laedt={daten.arten.isPending}
        fehler={daten.arten.error}
        erneutLaden={() => void daten.arten.refetch()}
        auftrag={juengster(auftraege, ["species"])}
        anfordern={() => anfordern.mutate({ art: "species" })}
        fordertAn={anfordern.isPending && anfordern.variables?.art === "species"}
        gewaehlt={gewaehltId}
        waehle={setzeGewaehlt}
        zettel={zettel}
        foto={foto}
        karteUnterFoto={karteUnterFoto}
      />
    ),
    zaehlung: (
      <Zaehlungen
        zaehlungen={daten.zaehlungen.data}
        markierungen={daten.alleMarkierungen}
        laedt={daten.zaehlungen.isPending}
        fehler={daten.zaehlungen.error}
        erneutLaden={() => void daten.zaehlungen.refetch()}
        auftrag={juengster(auftraege, ["detection", "crowns"])}
        anfordern={() => anfordern.mutate({ art: "counts" })}
        fordertAn={anfordern.isPending && anfordern.variables?.art === "counts"}
        bestimmen={{
          kann: (m) => m.group !== null && bestimmbar.has(m.group),
          ausloesen: (m) => {
            anfordern.mutate({ art: "species", body: { detection_id: m.id } });
            setzeReiter("arten");
          },
          laeuft: anfordern.isPending ? (anfordern.variables?.body?.detection_id ?? null) : null,
        }}
        zusatz={
          <Vorlagen
            foto={foto}
            beispiele={beispiele}
            markieren={beispielModus}
            setzeMarkieren={(an) => {
              setzeBeispielModus(an);
              setzeAuswahl(an);
            }}
            entfernen={(index) => setzeBeispiele((alt) => alt.filter((_, i) => i !== index))}
            leeren={() => setzeBeispiele([])}
          />
        }
      />
    ),
    struktur: (
      <StrukturAnsicht
        struktur={aktuelleStruktur}
        laedt={daten.struktur.isPending}
        fehler={daten.struktur.error}
        erneutLaden={() => void daten.struktur.refetch()}
        auftrag={juengster(auftraege, ["structure"])}
        anfordern={() => anfordern.mutate({ art: "structure" })}
        fordertAn={anfordern.isPending && anfordern.variables?.art === "structure"}
        karteSichtbar={vergleich.schicht === "clusters"}
        karteUmschalten={() =>
          setzeVergleich((alt) => ({ ...alt, schicht: alt.schicht === "clusters" ? null : "clusters" }))
        }
      />
    ),
    kontext: (
      <KontextAnsicht
        daten={daten.kontext.data}
        laedt={daten.kontext.isPending}
        fehler={daten.kontext.error}
        erneutLaden={() => void daten.kontext.refetch()}
        anfordern={() => anfordern.mutate({ art: "context" })}
        fordertAn={anfordern.isPending && anfordern.variables?.art === "context"}
        oeffneBeleg={setzeBeleg}
      />
    ),
    belege: (
      <Belege
        belege={daten.belege.data}
        laedt={daten.belege.isPending}
        fehler={daten.belege.error}
        erneutLaden={() => void daten.belege.refetch()}
        oeffnen={setzeBeleg}
      />
    ),
    verlauf: (
      <Verlauf
        auftraege={auftraege}
        laedt={daten.auftraege.isPending}
        fehler={daten.auftraege.error}
        erneutLaden={() => void daten.auftraege.refetch()}
      />
    ),
  } satisfies Record<ReiterId, React.ReactNode>;

  const zahlen: Partial<Record<ReiterId, number>> = {
    belege: daten.belege.data?.length || undefined,
  };

  const bestimmen = (region: Region) => {
    if (beispielModus) {
      // Die Auswahl bleibt offen, damit sich das nächste Beispiel gleich markieren lässt.
      const neu = [...beispiele, region].slice(0, MAX_BEISPIELE);
      setzeBeispiele(neu);
      if (neu.length >= MAX_BEISPIELE) auswahlBeenden(false);
      return;
    }
    anfordern.mutate({ art: "species", body: { region } });
    setzeAuswahl(false);
    setzeReiter("arten");
  };
  const auswahlBeenden = (an: boolean) => {
    setzeAuswahl(an);
    if (!an) setzeBeispielModus(false);
  };

  return (
    <div className="seite foto-seite">
      <div className="foto-kopf">
        <div className="foto-titel">
          <h1>{foto.file_name}</h1>
          {/* Eigene Zeile für das Ergebnis, mit reservierter Höhe, damit beim Eintreffen nichts springt. */}
          <p className="foto-bestimmung">
            {ganzes?.top && (
              <span className="foto-art">
                <Artpaar wissenschaftlich={ganzes.top.canonical_name} volksname={volksname(ganzes.top, sprache)} />{" "}
                {ganzes.top_probability !== null && (
                  <Wert wert={ganzes.top_probability} kalibriert={ganzes.calibrated} leise={ganzes.needs_review && istUnsicher(ganzes.review_reasons)} />
                )}
                {/* Die Liste lässt sich ohne Vorwissen zeigen. Der Kopf nennt, auf welche Liste er sich bezieht. */}
                {ganzes.top_probability !== null && ganzes.prior.used && <span className="wert-modell"> {t("arten.mit")}</span>}
                {ganzes.prediction_set.length > 1 && (
                  <span className="wert-modell">, {t("arten.mengeKurz", { anzahl: zahl(ganzes.prediction_set.length) })}</span>
                )}
              </span>
            )}
            {ganzes?.needs_review && (
              <Abzeichen art={istUnsicher(ganzes.review_reasons) ? "unsicher" : "hinweis"} symbol={pruefSymbol(ganzes.review_reasons)}>
                {t(pruefSchluessel(ganzes.review_reasons))}
              </Abzeichen>
            )}
            {/* Eine große Menge neben einem hohen Wert verlangt eine Erklärung. Sie steht im Reiter Arten. */}
            {/* Im Reiter Arten bleibt der Platz frei, damit das Foto beim Wechsel der Reiter nicht springt. Der
                Knopf steht hinter dem Abzeichen, so bleibt der freie Platz am Ende der Zeile. */}
            {ganzes && ganzes.calibrated && ganzes.prediction_set.length > 1 && (ganzes.top_probability ?? 0) >= ganzes.set_level && (
              <button
                type="button"
                className="foto-warum"
                onClick={() => setzeReiter("arten")}
                data-verborgen={reiter === "arten" || undefined}
                tabIndex={reiter === "arten" ? -1 : undefined}
                aria-hidden={reiter === "arten" || undefined}
              >
                {t("arten.warumMenge", { anzahl: zahl(ganzes.prediction_set.length) })}
              </button>
            )}
            {/* Verdrängt das Vorwissen den ersten Kandidaten des Bildes, steht das Bildergebnis gleichrangig daneben. */}
            {bildAllein?.top && bildAllein.top_probability !== null && (
              <span className="foto-art foto-art-bild">
                <span className="wert-modell">{t("arten.bildAllein")}</span>{" "}
                <Artpaar wissenschaftlich={bildAllein.top.canonical_name} volksname={volksname(bildAllein.top, sprache)} />{" "}
                <Wert wert={bildAllein.top_probability} kalibriert={bildAllein.calibrated} />
              </span>
            )}
          </p>
          <ul className="aufzaehlung foto-meta">
            {erhebung.data && (
              <li className="foto-erhebung">
                <Link to={`/erhebungen/${erhebung.data.id}`}>{erhebung.data.name}</Link>
              </li>
            )}
            <li>
              {/* Solange eine Prüfung offen ist, steht die fertige Auswertung nicht als Erfolg da. */}
              <Abzeichen
                art={
                  foto.status === "FAILED"
                    ? "fehler"
                    : foto.status !== "ANALYSED"
                      ? "hinweis"
                      : ganzes?.needs_review
                        ? "neutral"
                        : "erfolg"
                }
              >
                {t(`fotostatus.${foto.status}` as Schluessel)}
              </Abzeichen>
            </li>
            {foto.capture_kind && <li>{t(`aufnahmeart.${foto.capture_kind}` as Schluessel)}</li>}
            {/* Werte aus dem Simulator stehen nie ohne Kennzeichnung neben einem Foto. */}
            {ganzes?.model.startsWith(SIMULATOR) && (
              <li>
                <Abzeichen art="automatisch">{t("ergebnis.simulator")}</Abzeichen>
              </li>
            )}
          </ul>
        </div>
        <nav className="foto-blaettern" aria-label={t("foto.blaettern")}>
          {voriges ? (
            <Link className="knopf" data-art="leise" data-groesse="klein" to={`/fotos/${voriges.id}`} aria-label={t("foto.voriges", { datei: voriges.file_name })}>
              <ChevronLeft aria-hidden="true" />
              {t("foto.vorigesKurz")}
            </Link>
          ) : (
            // Gesperrt statt fehlend, damit die Leiste beim ersten Foto nicht springt.
            <Knopf art="leise" groesse="klein" disabled>
              <ChevronLeft aria-hidden="true" />
              {t("foto.vorigesKurz")}
            </Knopf>
          )}
          {index >= 0 && <span className="foto-position">{t("foto.position", { nummer: zahl(index + 1), anzahl: zahl(liste.length) })}</span>}
          {naechstes ? (
            <Link className="knopf" data-art="leise" data-groesse="klein" to={`/fotos/${naechstes.id}`} aria-label={t("foto.naechstes", { datei: naechstes.file_name })}>
              {t("foto.naechstesKurz")}
              <ChevronRight aria-hidden="true" />
            </Link>
          ) : (
            <Knopf art="leise" groesse="klein" disabled>
              {t("foto.naechstesKurz")}
              <ChevronRight aria-hidden="true" />
            </Knopf>
          )}
        </nav>
      </div>
      {anfordern.isError && <Meldung art="fehler">{fehlerText(anfordern.error, sprache, t("fehler.unbekannt"))}</Meldung>}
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
            umschalten={umschalten}
            auswahlAktiv={auswahl}
            setzeAuswahlAktiv={auswahlBeenden}
            bestimmen={bestimmen}
            bestimmtGerade={!beispielModus && anfordern.isPending && anfordern.variables?.art === "species"}
            auswahlTexte={
              beispielModus
                ? { knopf: t("vorlage.markieren"), anwenden: t("vorlage.uebernehmen"), hilfe: t("vorlage.markierenHilfe") }
                : undefined
            }
            hoehe="var(--betrachter-hoehe, 100%)"
            werkzeuge={ebenenwahl.length ? <Ebenenwahl ebenen={ebenenwahl} aendern={aendern} /> : null}
          />
          {kartenErgebnis?.prior.cell && (
            /* Den Namen trägt der Kartenrahmen darin, ein zweiter Bereich gleichen Namens wäre doppelt. */
            <div className="foto-umkreis" ref={umkreisMessen}>
              <Abfragegebiet ergebnis={kartenErgebnis} foto={foto} hoehe="100%" kompakt />
            </div>
          )}
        </div>
        <aside className="foto-rechts" aria-label={t("foto.ergebnisse")}>
          <p className="nur-vorleser" role="status">
            {ansage}
          </p>
          <p className="foto-laufend">
            {offeneAnzahl ? t("foto.laufend", { anzahl: zahl(offeneAnzahl) }) : " "}
          </p>
          <Reiter
            beschriftung={t("foto.ergebnisse")}
            aktiv={reiter}
            wechsel={(id) => setzeReiter(id as ReiterId)}
            eintraege={REITER.map((id) => ({
              id,
              titel: t(`foto.reiter.${id}` as Schluessel),
              zahl: zahlen[id],
              inhalt: reiterInhalt[id],
            }))}
          />
        </aside>
      </div>
      <BelegDialog id={beleg} schliessen={() => setzeBeleg(null)} />
    </div>
  );
}
