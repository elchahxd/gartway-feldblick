import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ExpressionSpecification } from "maplibre-gl";
import { ChartColumn, ImageUp, Info, MapPin, MapPinOff, Share2, Smartphone, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";
import { api } from "../api/client";
import { useSitzung } from "../api/sitzung";
import { Ebenenwahl, Legende, Symbolmarke, type Ebene, type LegendenEintrag } from "../components/Daten";
import { Abzeichen, Auswahl, Knopf, Kontrollkasten, Meldung, Textfeld } from "../components/Grundbausteine";
import { Reiter, Tabelle, type Spalte } from "../components/Struktur";
import { FehlerZustand, fehlerText, LeerZustand, Skelett } from "../components/Zustaende";
import { Freigabe } from "../erhebung/Freigabe";
import { Upload, type Lizenz } from "../erhebung/Upload";
import { useSprache, type Schluessel } from "../i18n";
import { umfangVon } from "../karte/Gebiet";
import { farbwert, Karte, type Farbe, type KartenEbene, type Umfang } from "../karte/Karte";
import { luftbilderImAusschnitt, type Kartenbild, type Luftbildumriss } from "../karte/luftbilder";
import { istGrob, kreis, kreisUmfang, ortshinweis, umfangDerOrte } from "../karte/ortsunsicherheit";
import { useBrotkrumen } from "../shell/Pfad";
import { statusArt, type Erhebung as ErhebungDaten } from "./Projekt";
import type { Projekt } from "./Projekte";
import { datenfarbe, landfarbe } from "../karte/farben";
import type { Form, KartenSymbol } from "../karte/symbole";

type FotoStatus = "UPLOADED" | "PROCESSING" | "ANALYSED" | "FAILED";

interface FotoMerkmal {
  id: string;
  file_name: string;
  status: FotoStatus;
  capture_kind: string | null;
  uncertain: boolean;
  plot: string | null;
  landcover: number | null;
  captured_at: string | null;
  /** Halbmesser der Ortsunsicherheit in Metern. */
  location_accuracy_m: number | null;
  location_source: string | null;
}

interface Kartendaten {
  area: GeoJSON.MultiPolygon | null;
  plot_extent: GeoJSON.Polygon | null;
  photos: GeoJSON.FeatureCollection<GeoJSON.Point, FotoMerkmal>;
  photos_without_location: FotoMerkmal[];
  plots: GeoJSON.FeatureCollection<GeoJSON.Polygon, { id: string; code: string; area_m2: number; origin: string; landcover: number | null }>;
  crowns: GeoJSON.FeatureCollection<GeoJSON.Polygon, { id: string; photo_id: string; probability: number | null; area_m2: number | null }>;
  /** Umrisse georeferenzierter Luftbilder, die Ecken in der Reihenfolge des Bildes. */
  aerials: { type: "FeatureCollection"; features: Luftbildumriss[] };
  landcover: { source: string; classes: Record<string, { de: string; en: string }> };
}

interface Schutzgebiete {
  type: "FeatureCollection";
  features: GeoJSON.Feature<GeoJSON.Geometry, { kategorie: string; kategorie_name: { de: string; en: string } | string | null; name: string; kennung: string }>[];
  truncated: boolean;
  attribution: string;
}

const STATUS: FotoStatus[] = ["UPLOADED", "PROCESSING", "ANALYSED", "FAILED"];
const AUFNAHMEARTEN = ["CLOSEUP", "TOPDOWN", "OBLIQUE", "LANDSCAPE", "AERIAL"];

/* Datenfarben nach Okabe-Ito, Zuordnung fest je Wert. */
const STATUSFARBE: Record<FotoStatus, string> = {
  UPLOADED: "daten-5",
  PROCESSING: "daten-2",
  ANALYSED: "daten-3",
  FAILED: "daten-6",
};
const farbe = datenfarbe;
/* Jeder Status hat zusätzlich eine eigene Form, damit er nicht allein an der Farbe hängt. */
const STATUSFORM: Record<FotoStatus, Form> = {
  UPLOADED: "ring",
  PROCESSING: "raute",
  ANALYSED: "kreis",
  FAILED: "dreieck",
};

function fotoSymbol(status: FotoStatus, unsicher = false): KartenSymbol {
  return { form: STATUSFORM[status], farbe: farbe(STATUSFARBE[status]), rand: unsicher ? farbe("daten-8") : undefined };
}

function landAusdruck(codes: number[]): Farbe {
  if (!codes.length) return farbwert("grau-300", "#aab2ae");
  const paare = codes.flatMap((c) => [c, landfarbe(c)]);
  return ["match", ["coalesce", ["get", "landcover"], -1], ...paare, farbwert("grau-300", "#aab2ae")] as unknown as Farbe;
}

function OrtEingabe({ foto, speichern, laeuft }: { foto: FotoMerkmal; speichern: (lat: number, lon: number) => void; laeuft: boolean }) {
  const { t } = useSprache();
  const [breite, setzeBreite] = useState("");
  const [laenge, setzeLaenge] = useState("");
  const lat = Number(breite.replace(",", "."));
  const lon = Number(laenge.replace(",", "."));
  const gueltig = breite.trim() !== "" && laenge.trim() !== "" && Math.abs(lat) <= 90 && Math.abs(lon) <= 180;
  const senden = (e: FormEvent) => {
    e.preventDefault();
    if (gueltig) speichern(lat, lon);
  };
  return (
    <form className="ort-eingabe" onSubmit={senden} aria-label={t("ort.eingabeFuer", { datei: foto.file_name })}>
      <Textfeld beschriftung={t("ort.breite")} inputMode="decimal" value={breite} onChange={(e) => setzeBreite(e.target.value)} />
      <Textfeld beschriftung={t("ort.laenge")} inputMode="decimal" value={laenge} onChange={(e) => setzeLaenge(e.target.value)} />
      <Knopf type="submit" groesse="klein" disabled={!gueltig} laedt={laeuft}>
        {t("ort.speichern")}
      </Knopf>
    </form>
  );
}

export function Erhebung() {
  const { erhebungId = "" } = useParams();
  const { t, sprache, zahl, datum, datumZeit } = useSprache();
  const { hatRolle } = useSitzung();
  const client = useQueryClient();
  const [ansicht, setzeAnsicht] = useState("karte");
  const [uploadOffen, setzeUploadOffen] = useState<boolean | null>(null);
  const [freigabeOffen, setzeFreigabeOffen] = useState(false);
  const [statusFilter, setzeStatusFilter] = useState<string>("alle");
  const [artFilter, setzeArtFilter] = useState<string>("alle");
  const [nurUnsicher, setzeNurUnsicher] = useState(false);
  const [gewaehlt, setzeGewaehlt] = useState<FotoMerkmal | null>(null);
  const [setzeOrtFuer, setzeSetzeOrtFuer] = useState<FotoMerkmal | null>(null);
  const [ausschnitt, setzeAusschnitt] = useState<{ umfang: Umfang; zoom: number } | null>(null);
  const [ebenen, setzeEbenen] = useState<Ebene[]>([
    { id: "fotos", name: "", sichtbar: true, deckkraft: 1 },
    { id: "flaechen", name: "", sichtbar: true, deckkraft: 0.25 },
    { id: "kronen", name: "", sichtbar: true, deckkraft: 0.35 },
    { id: "luftbilder", name: "", sichtbar: true, deckkraft: 1 },
    { id: "landbedeckung", name: "", sichtbar: false, deckkraft: 0.5 },
    { id: "schutzgebiete", name: "", sichtbar: false, deckkraft: 0.15 },
  ]);

  const erhebung = useQuery({
    queryKey: ["erhebung", erhebungId],
    queryFn: () => api<ErhebungDaten>(`/api/v1/surveys/${erhebungId}`),
  });
  const projektId = erhebung.data?.project_id ?? "";
  const projekt = useQuery({
    queryKey: ["projekt", projektId],
    queryFn: () => api<Projekt>(`/api/v1/projects/${projektId}`),
    enabled: Boolean(projektId),
  });
  const karte = useQuery({
    queryKey: ["erhebung", erhebungId, "karte"],
    queryFn: () => api<Kartendaten>(`/api/v1/surveys/${erhebungId}/map`),
    refetchInterval: (q) =>
      q.state.data?.photos.features.some((f) => f.properties.status === "PROCESSING" || f.properties.status === "UPLOADED")
        ? 5000
        : false,
  });

  useBrotkrumen([
    ...(projekt.data ? [{ text: projekt.data.name, ziel: `/projekte/${projektId}` }] : []),
    ...(erhebung.data ? [{ text: erhebung.data.name }] : []),
  ]);

  const sichtbar = useCallback((id: string) => ebenen.find((e) => e.id === id)?.sichtbar ?? false, [ebenen]);
  const deckkraft = useCallback((id: string) => ebenen.find((e) => e.id === id)?.deckkraft ?? 1, [ebenen]);
  const zoomReicht = (ausschnitt?.zoom ?? 0) >= 8;
  const schutzUmfang = ausschnitt?.umfang.map((w) => Math.round(w * 1000) / 1000).join(",");
  const schutz = useQuery({
    queryKey: ["schutzgebiete", schutzUmfang],
    queryFn: () => api<Schutzgebiete>(`/api/v1/protected-areas?bbox=${schutzUmfang ?? ""}&limit=300`),
    enabled: Boolean(schutzUmfang) && zoomReicht && (sichtbar("schutzgebiete") || ansicht === "liste"),
    staleTime: 300_000,
  });

  const ortSetzen = useMutation({
    mutationFn: ({ foto, lat, lon }: { foto: FotoMerkmal; lat: number; lon: number }) =>
      api(`/api/v1/photos/${foto.id}`, {
        methode: "PATCH",
        body: { lat, lon, location_source: "MAP" },
      }),
    onSuccess: () => {
      setzeSetzeOrtFuer(null);
      void client.invalidateQueries({ queryKey: ["erhebung", erhebungId] });
    },
  });

  const passt = useCallback(
    (f: FotoMerkmal) =>
      (statusFilter === "alle" || f.status === statusFilter) &&
      (artFilter === "alle" || f.capture_kind === artFilter) &&
      (!nurUnsicher || f.uncertain),
    [statusFilter, artFilter, nurUnsicher],
  );

  const daten = karte.data;
  const gefiltert = useMemo(
    () => (daten ? { ...daten.photos, features: daten.photos.features.filter((f) => passt(f.properties)) } : null),
    [daten, passt],
  );
  const landCodes = useMemo(() => Object.keys(daten?.landcover.classes ?? {}).map(Number), [daten]);
  const umfang = useMemo<Umfang | null>(() => {
    if (!daten) return null;
    return (
      umfangVon(daten.area) ??
      umfangVon(daten.plot_extent) ??
      // Ein grober Ort zählt mit seinem Kreis, damit die Karte nicht auf einen Punkt zoomt, der
      // nur für ein Gebiet steht.
      umfangDerOrte(
        daten.photos.features.map((f) => ({
          lon: f.geometry.coordinates[0] ?? 0,
          lat: f.geometry.coordinates[1] ?? 0,
          genauigkeit: f.properties.location_accuracy_m,
        })),
      )
    );
  }, [daten]);

  // Kreis der Ortsunsicherheit des gewählten Fotos. Ort, Halbmesser und Herkunft kommen aus den
  // aktuellen Daten der Karte, damit ein verschobenes Foto seinen Kreis mitnimmt.
  const gewaehltId = gewaehlt?.id;
  const unsicherheit = useMemo(() => {
    const merkmal = gewaehltId ? daten?.photos.features.find((f) => f.properties.id === gewaehltId) : undefined;
    const [lon, lat] = merkmal?.geometry.coordinates ?? [];
    const meter = merkmal?.properties.location_accuracy_m;
    if (!merkmal || lon === undefined || lat === undefined || !istGrob(meter)) return null;
    return {
      meter,
      herkunft: merkmal.properties.location_source,
      flaeche: kreis(lon, lat, meter),
      umfang: kreisUmfang(lon, lat, meter),
    };
  }, [daten, gewaehltId]);
  const kreisDaten = useMemo<GeoJSON.FeatureCollection>(
    () => ({ type: "FeatureCollection", features: unsicherheit ? [unsicherheit.flaeche] : [] }),
    [unsicherheit],
  );

  // Der Name des gewählten Fotos kommt in den Blick, wenn er außerhalb des Fensters liegt, etwa
  // im schmalen Fenster unter der Karte. Die Seite rollt dafür nur so weit wie nötig, damit Karte
  // und Auswahl eines Bündels stehen bleiben.
  const auswahlKopf = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (gewaehltId) auswahlKopf.current?.scrollIntoView?.({ block: "nearest" });
  }, [gewaehltId]);

  // Vorschaubilder der Luftbilder im Ausschnitt. Der Vergleich über den Text hält die Liste
  // gleich, solange sich die Auswahl nicht ändert, und die Karte führt dann nichts nach.
  const luftbildWahl = useMemo(
    () => JSON.stringify(sichtbar("luftbilder") ? luftbilderImAusschnitt(daten?.aerials.features ?? [], ausschnitt) : []),
    [daten, ausschnitt, sichtbar],
  );
  const luftbilder = useMemo(() => JSON.parse(luftbildWahl) as Kartenbild[], [luftbildWahl]);

  const kartenEbenen = useMemo<KartenEbene[]>(() => {
    if (!daten || !gefiltert) return [];
    const leer: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };
    const bilder = Object.fromEntries(
      STATUS.flatMap((s) => [
        [`foto-${s}`, fotoSymbol(s)],
        [`foto-${s}-unsicher`, fotoSymbol(s, true)],
      ]),
    );
    const bild = ["concat", "foto-", ["get", "status"], ["case", ["boolean", ["get", "uncertain"], false], "-unsicher", ""]] as ExpressionSpecification;
    return [
      {
        id: "gebiet",
        art: "flaechen",
        daten: { type: "FeatureCollection", features: daten.area ? [{ type: "Feature", properties: {}, geometry: daten.area }] : [] },
        farbe: farbwert("akzent", "#2a4d80"),
        deckkraft: 0.04,
        gestrichelt: true,
      },
      {
        id: "schutzgebiete",
        art: "flaechen",
        daten: schutz.data ?? leer,
        farbe: farbe("daten-3"),
        deckkraft: deckkraft("schutzgebiete"),
        gestrichelt: true,
        sichtbar: sichtbar("schutzgebiete"),
      },
      {
        id: "land-flaechen",
        art: "flaechen",
        daten: daten.plots,
        farbe: landAusdruck(landCodes),
        rand: farbwert("grau-700", "#363e3a"),
        deckkraft: deckkraft("landbedeckung"),
        sichtbar: sichtbar("landbedeckung"),
      },
      {
        id: "luftbilder",
        art: "bilder",
        bilder: luftbilder,
        deckkraft: deckkraft("luftbilder"),
        sichtbar: sichtbar("luftbilder"),
      },
      {
        id: "luftbild-umrisse",
        art: "linie",
        daten: daten.aerials,
        farbe: farbwert("grau-700", "#363e3a"),
        sichtbar: sichtbar("luftbilder"),
      },
      {
        id: "flaechen",
        art: "flaechen",
        daten: daten.plots,
        farbe: farbwert("akzent", "#2a4d80"),
        rand: farbwert("akzent", "#2a4d80"),
        deckkraft: deckkraft("flaechen"),
        sichtbar: sichtbar("flaechen"),
        klickbar: true,
        // Kleine Probeflächen verschwinden unter den Fotopunkten. Die Kennung bleibt lesbar.
        etikett: "code",
      },
      {
        id: "kronen",
        art: "flaechen",
        daten: daten.crowns,
        farbe: farbe("daten-1"),
        deckkraft: deckkraft("kronen"),
        sichtbar: sichtbar("kronen"),
      },
      {
        id: "unsicherheit",
        art: "flaechen",
        daten: kreisDaten,
        farbe: farbwert("grau-700", "#363e3a"),
        deckkraft: 0.1,
        gestrichelt: true,
      },
      {
        id: "land-punkte",
        art: "punkte",
        daten: daten.photos,
        // Der Hof hat einen schmalen grauen Saum, damit auch Gelb vor der hellen Grundkarte
        // erkennbar bleibt. Der schwarze Rand bleibt den unsicheren Punkten vorbehalten.
        farbe: landAusdruck(landCodes),
        rand: farbe("grau-500"),
        randbreite: 1.5,
        radius: 13,
        sichtbar: sichtbar("landbedeckung"),
      },
      {
        id: "fotos",
        art: "punkte",
        daten: gefiltert,
        farbe: farbe("grau-400"),
        symbole: { ausdruck: bild, bilder },
        buendeln: true,
        klickbar: true,
        sichtbar: sichtbar("fotos"),
        wahl: (eigenschaften) => {
          const foto = eigenschaften as unknown as FotoMerkmal;
          return {
            schluessel: foto.id,
            name: foto.file_name,
            bild: `/api/v1/photos/${foto.id}/image/klein`,
            zusatz: (
              <>
                <Symbolmarke symbol={fotoSymbol(foto.status, Boolean(foto.uncertain))} />
                {t(`fotostatus.${foto.status}` as Schluessel)}
                {foto.uncertain ? ` · ${t("foto.unsicher")}` : ""}
              </>
            ),
          };
        },
      },
    ];
  }, [daten, gefiltert, schutz.data, sichtbar, deckkraft, landCodes, luftbilder, kreisDaten, t]);

  if (erhebung.isPending) {
    return (
      <div className="seite" aria-busy="true">
        <Skelett zeilen={1} hoehe={32} />
        <Skelett zeilen={1} hoehe={480} />
      </div>
    );
  }
  if (erhebung.isError) {
    return (
      <div className="seite">
        <FehlerZustand fehler={erhebung.error} erneut={() => void erhebung.refetch()} />
      </div>
    );
  }
  const e = erhebung.data;
  const offen = e.status !== "CLOSED" && hatRolle("CONTRIBUTOR");
  const zeigeUpload = offen && (uploadOffen ?? e.photos === 0);
  const ohneOrt = daten?.photos_without_location ?? [];
  const alleFotos = daten ? [...daten.photos.features.map((f) => f.properties), ...ohneOrt] : [];
  const fotosGefiltert = alleFotos.filter(passt);
  const ortVon = new Map(daten?.photos.features.map((f) => [f.properties.id, f.geometry.coordinates]) ?? []);

  // Zeitraum und Kameras rechnet der Server über alle Fotos der Erhebung.
  const von = e.captured_from;
  const bis = e.captured_to;
  const kameras = e.cameras;

  const landName = (code: number | null) =>
    code === null ? t("allgemein.unbekannt") : (daten?.landcover.classes[String(code)]?.[sprache] ?? String(code));
  const artName = (art: string | null) => (art ? t(`aufnahmeart.${art}` as Schluessel) : t("allgemein.offen"));

  const fotoSpalten: Spalte<FotoMerkmal>[] = [
    { id: "datei", titel: t("foto.datei"), wert: (f) => f.file_name, anzeige: (f) => <Link to={`/fotos/${f.id}`}>{f.file_name}</Link> },
    {
      id: "status",
      titel: t("foto.status"),
      wert: (f) => f.status,
      anzeige: (f) => (
        <span className="reihe-eng">
          <Abzeichen art={f.status === "FAILED" ? "fehler" : f.status === "ANALYSED" ? "erfolg" : "neutral"}>
            {t(`fotostatus.${f.status}` as Schluessel)}
          </Abzeichen>
          {f.uncertain && <Abzeichen art="unsicher">{t("foto.unsicher")}</Abzeichen>}
        </span>
      ),
    },
    { id: "art", titel: t("foto.aufnahmeart"), wert: (f) => artName(f.capture_kind) },
    { id: "flaeche", titel: t("foto.probeflaeche"), wert: (f) => f.plot ?? "" },
    {
      id: "ort",
      titel: t("foto.ort"),
      wert: (f) => (ortVon.get(f.id) ? 1 : 0),
      anzeige: (f) => {
        const o = ortVon.get(f.id);
        return o ? <span className="ziffern">{`${zahl(o[1] ?? 0, 5)}, ${zahl(o[0] ?? 0, 5)}`}</span> : <Abzeichen art="warnung">{t("foto.ohneOrt")}</Abzeichen>;
      },
    },
    { id: "land", titel: t("ebene.landbedeckung"), wert: (f) => landName(f.landcover) },
    { id: "zeit", titel: t("foto.aufnahmezeit"), wert: (f) => f.captured_at, anzeige: (f) => (f.captured_at ? datumZeit(f.captured_at) : "") },
  ];
  const flaechenSpalten: Spalte<Kartendaten["plots"]["features"][number]>[] = [
    { id: "code", titel: t("flaechen.code"), wert: (f) => f.properties.code },
    { id: "flaeche", titel: t("flaechen.flaeche"), wert: (f) => f.properties.area_m2, anzeige: (f) => `${zahl(f.properties.area_m2, 1)} m²`, zahl: true },
    { id: "herkunft", titel: t("flaechen.herkunft"), wert: (f) => t(`herkunft.${f.properties.origin}` as Schluessel) },
    { id: "land", titel: t("ebene.landbedeckung"), wert: (f) => landName(f.properties.landcover) },
  ];
  const schutzSpalten: Spalte<Schutzgebiete["features"][number]>[] = [
    { id: "name", titel: t("schutz.name"), wert: (f) => f.properties.name },
    {
      id: "kategorie",
      titel: t("schutz.kategorie"),
      wert: (f) => {
        const k = f.properties.kategorie_name;
        return typeof k === "string" ? k : (k?.[sprache] ?? f.properties.kategorie);
      },
    },
    { id: "kennung", titel: t("schutz.kennung"), wert: (f) => f.properties.kennung },
  ];

  const legendeFotos: LegendenEintrag[] = [
    ...STATUS.map((s) => ({ text: t(`fotostatus.${s}` as Schluessel), farbe: farbe(STATUSFARBE[s]), symbol: fotoSymbol(s) })),
    { text: t("legende.unsicherRand"), farbe: farbe("daten-8"), symbol: fotoSymbol("ANALYSED", true) },
  ];
  // Die Landbedeckung erscheint als Hof um den Fotopunkt und als Füllung der Probeflächen.
  const legendeLand: LegendenEintrag[] = landCodes.map((c) => ({ text: landName(c), farbe: landfarbe(c), form: "ring" as const }));
  const quellen = [
    ...(sichtbar("landbedeckung") && daten ? [daten.landcover.source] : []),
    ...(sichtbar("schutzgebiete") && schutz.data ? [schutz.data.attribution] : []),
  ];
  // Ebenen ohne Inhalt sagen das, statt eingeschaltet nichts zu zeigen.
  const anzahlFlaechen = daten?.plots.features.length ?? 0;
  const anzahlKronen = daten?.crowns.features.length ?? 0;
  const anzahlLuftbilder = daten?.aerials.features.length ?? 0;
  const hinweise: Record<string, string> = {
    ...(anzahlFlaechen ? {} : { flaechen: t("ebene.keineFlaechen") }),
    ...(anzahlKronen ? {} : { kronen: t("ebene.keineKronen") }),
    ...(anzahlLuftbilder ? {} : { luftbilder: t("ebene.keineLuftbilder") }),
  };
  const legendeKarte: LegendenEintrag[] = [
    ...(daten?.area ? [{ text: t("legende.gebiet"), farbe: farbwert("akzent", "#2a4d80"), form: "strich" as const }] : []),
    ...(sichtbar("flaechen") && anzahlFlaechen ? [{ text: t("ebene.probeflaechen"), farbe: farbwert("akzent", "#2a4d80"), form: "rahmen" as const }] : []),
    ...(sichtbar("kronen") && anzahlKronen ? [{ text: t("ebene.kronen"), farbe: farbe("daten-1"), form: "flaeche" as const }] : []),
    ...(sichtbar("luftbilder") && anzahlLuftbilder
      ? [{ text: t("ebene.luftbilder"), farbe: farbwert("grau-700", "#363e3a"), form: "rahmen" as const }]
      : []),
    ...(unsicherheit ? [{ text: t("ort.kreis"), farbe: farbwert("grau-700", "#363e3a"), form: "umkreis" as const }] : []),
  ];
  const ortHinweis = unsicherheit ? ortshinweis({ t, zahl }, unsicherheit.meter, unsicherheit.herkunft) : null;
  const namen: Record<string, string> = {
    fotos: t("ebene.fotos"),
    flaechen: t("ebene.probeflaechen"),
    kronen: t("ebene.kronen"),
    luftbilder: t("ebene.luftbilder"),
    landbedeckung: t("ebene.landbedeckung"),
    schutzgebiete: t("ebene.schutzgebiete"),
  };

  const filter = (
    <div className="filterleiste" role="group" aria-label={t("filter.titel")}>
      <Auswahl
        beschriftung={t("foto.status")}
        value={statusFilter}
        onChange={(ev) => setzeStatusFilter(ev.target.value)}
        optionen={[{ wert: "alle", text: t("filter.alle") }, ...STATUS.map((s) => ({ wert: s, text: t(`fotostatus.${s}` as Schluessel) }))]}
      />
      <Auswahl
        beschriftung={t("foto.aufnahmeart")}
        value={artFilter}
        onChange={(ev) => setzeArtFilter(ev.target.value)}
        optionen={[{ wert: "alle", text: t("filter.alle") }, ...AUFNAHMEARTEN.map((a) => ({ wert: a, text: artName(a) }))]}
      />
      <Kontrollkasten beschriftung={t("filter.nurUnsicher")} checked={nurUnsicher} onChange={(ev) => setzeNurUnsicher(ev.target.checked)} />
      <p className="filter-zahl" aria-live="polite">
        {t("filter.treffer", { anzahl: zahl(fotosGefiltert.length), gesamt: zahl(alleFotos.length) })}
      </p>
    </div>
  );

  const seitenleiste = (
    <aside className="karten-leiste" aria-label={t("karte.leiste")}>
      {gewaehlt && (
        <section className="karten-auswahl" aria-label={t("foto.auswahl")}>
          <div ref={auswahlKopf} className="reihe-zwischen karten-auswahl-kopf">
            <h2 className="titel-klein">{gewaehlt.file_name}</h2>
            <Knopf art="leise" groesse="klein" nurSymbol symbol={<X aria-hidden="true" />} onClick={() => setzeGewaehlt(null)}>
              {t("aktion.schliessen")}
            </Knopf>
          </div>
          <img className="vorschaubild" src={`/api/v1/photos/${gewaehlt.id}/image/klein`} alt={t("foto.vorschau", { datei: gewaehlt.file_name })} />
          {ortHinweis && (
            <p className="ort-hinweis" role="note">
              <Info aria-hidden="true" />
              <span>
                <strong>{ortHinweis}</strong> {t("ort.kreisHinweis")}
              </span>
            </p>
          )}
          <dl className="angaben">
            <dt>{t("foto.status")}</dt>
            <dd>{t(`fotostatus.${gewaehlt.status}` as Schluessel)}</dd>
            <dt>{t("foto.aufnahmeart")}</dt>
            <dd>{artName(gewaehlt.capture_kind)}</dd>
            <dt>{t("foto.probeflaeche")}</dt>
            <dd>{gewaehlt.plot ?? t("allgemein.keine")}</dd>
            <dt>{t("ebene.landbedeckung")}</dt>
            <dd>{landName(gewaehlt.landcover)}</dd>
          </dl>
          <Link className="knopf" data-art="haupt" data-groesse="klein" to={`/fotos/${gewaehlt.id}`}>
            {t("foto.oeffnen")}
          </Link>
        </section>
      )}
      <Ebenenwahl
        ebenen={ebenen.map((eb) => ({ ...eb, name: namen[eb.id] ?? eb.id, hinweis: hinweise[eb.id] }))}
        aendern={(id, aenderung) => setzeEbenen((alt) => alt.map((eb) => (eb.id === id ? { ...eb, ...aenderung } : eb)))}
      />
      {legendeKarte.length > 0 && <Legende titel={t("legende.karte")} eintraege={legendeKarte} />}
      {sichtbar("fotos") && <Legende titel={t("ebene.fotos")} eintraege={legendeFotos} />}
      {sichtbar("landbedeckung") && (
        <Legende titel={t("legende.landbedeckungOrt")} eintraege={legendeLand.length ? legendeLand : [{ text: t("legende.keineDaten"), farbe: farbwert("grau-300", "#aab2ae"), form: "flaeche" }]} />
      )}
      {sichtbar("schutzgebiete") && (
        <p className="leiste-hinweis">
          {!zoomReicht
            ? t("schutz.naeher")
            : schutz.isPending
              ? t("zustand.laden")
              : t("schutz.anzahl", { anzahl: zahl(schutz.data?.features.length ?? 0) })}
        </p>
      )}
      {ohneOrt.length > 0 && offen && (
        <section className="ohne-ort" aria-label={t("ort.ohneTitel")}>
          <h2 className="titel-klein">{t("ort.ohneAnzahl", { anzahl: zahl(ohneOrt.length) })}</h2>
          <p className="leiste-hinweis">{t("ort.ohneHinweis")}</p>
          <ul>
            {ohneOrt.map((f) => (
              <li key={f.id}>
                <Link to={`/fotos/${f.id}`}>{f.file_name}</Link>
                <Knopf
                  art={setzeOrtFuer?.id === f.id ? "haupt" : "zweit"}
                  groesse="klein"
                  symbol={<MapPin aria-hidden="true" />}
                  aria-pressed={setzeOrtFuer?.id === f.id}
                  onClick={() => setzeSetzeOrtFuer(setzeOrtFuer?.id === f.id ? null : f)}
                >
                  {t("ort.aufKarte")}
                </Knopf>
              </li>
            ))}
          </ul>
        </section>
      )}
    </aside>
  );

  const kartenInhalt = karte.isPending ? (
    <Skelett zeilen={1} hoehe={520} />
  ) : karte.isError ? (
    <FehlerZustand fehler={karte.error} erneut={() => void karte.refetch()} />
  ) : (
    <div className="karten-layout">
      <div className="stapel">
        {setzeOrtFuer && (
          <Meldung art="hinweis">
            <span className="reihe-zwischen">
              {t("ort.klickHinweis", { datei: setzeOrtFuer.file_name })}
              <Knopf art="leise" groesse="klein" onClick={() => setzeSetzeOrtFuer(null)}>
                {t("aktion.abbrechen")}
              </Knopf>
            </span>
          </Meldung>
        )}
        {ortSetzen.isError && <Meldung art="fehler">{fehlerText(ortSetzen.error, sprache, t("fehler.unbekannt"))}</Meldung>}
        <Karte
          beschriftung={t("erhebung.karte")}
          ebenen={kartenEbenen}
          umfang={umfang}
          quellen={quellen}
          hoehe={560}
          zeiger={setzeOrtFuer ? "crosshair" : null}
          beiKlick={(ort) => {
            if (setzeOrtFuer && !ortSetzen.isPending) ortSetzen.mutate({ foto: setzeOrtFuer, lat: ort.lat, lon: ort.lng });
          }}
          beiMerkmal={(ebene, merkmal) => {
            if (setzeOrtFuer) return;
            if (ebene === "fotos") setzeGewaehlt(merkmal as unknown as FotoMerkmal);
          }}
          beiAusschnitt={(u, zoom) => setzeAusschnitt({ umfang: u, zoom })}
          markiert={gewaehlt?.id ?? null}
          blick={unsicherheit?.umfang ?? null}
        />
      </div>
      {seitenleiste}
    </div>
  );

  const listenInhalt = (
    <div className="stapel-gross">
      <div className="abschnitt-liste">
        <h2 id="liste-fotos" className="titel-abschnitt">
          {t("ebene.fotos")}
        </h2>
        {fotosGefiltert.length ? (
          <Tabelle spalten={fotoSpalten} zeilen={fotosGefiltert} schluessel={(f) => f.id} beschriftung={t("ebene.fotos")} hoehe={420} />
        ) : (
          <p className="leiste-hinweis">{t("filter.keineTreffer")}</p>
        )}
      </div>
      {ohneOrt.length > 0 && offen && (
        <div className="abschnitt-liste">
          <h2 id="liste-ohne-ort" className="titel-abschnitt">
            {t("ort.ohneAnzahl", { anzahl: zahl(ohneOrt.length) })}
          </h2>
          <ul className="ort-liste">
            {ohneOrt.map((f) => (
              <li key={f.id}>
                <span className="ort-datei">
                  <MapPinOff aria-hidden="true" />
                  {f.file_name}
                </span>
                <OrtEingabe
                  foto={f}
                  laeuft={ortSetzen.isPending}
                  speichern={(lat, lon) => ortSetzen.mutate({ foto: f, lat, lon })}
                />
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="abschnitt-liste">
        <h2 id="liste-flaechen" className="titel-abschnitt">
          {t("ebene.probeflaechen")}
        </h2>
        {daten?.plots.features.length ? (
          <Tabelle spalten={flaechenSpalten} zeilen={daten.plots.features} schluessel={(f) => f.properties.id} beschriftung={t("ebene.probeflaechen")} hoehe={320} />
        ) : (
          <p className="leiste-hinweis">{t("flaechen.keine")}</p>
        )}
      </div>
      <div className="abschnitt-liste">
        <h2 id="liste-kronen" className="titel-abschnitt">
          {t("ebene.kronen")}
        </h2>
        <p>{t("kronen.anzahl", { anzahl: zahl(daten?.crowns.features.length ?? 0) })}</p>
      </div>
      <div className="abschnitt-liste">
        <h2 id="liste-schutz" className="titel-abschnitt">
          {t("ebene.schutzgebiete")}
        </h2>
        {!zoomReicht ? (
          <p className="leiste-hinweis">{t("schutz.naeherListe")}</p>
        ) : schutz.data?.features.length ? (
          <>
            <Tabelle spalten={schutzSpalten} zeilen={schutz.data.features} schluessel={(f) => f.properties.kennung} beschriftung={t("ebene.schutzgebiete")} hoehe={280} />
            <p className="quelle">{schutz.data.attribution}</p>
          </>
        ) : (
          <p className="leiste-hinweis">{t("schutz.keine")}</p>
        )}
      </div>
    </div>
  );

  return (
    <div className="seite">
      <div className="seite-kopf">
        <div>
          <h1>{e.name}</h1>
          <p className="seite-unterzeile reihe-eng">
            <Abzeichen art={statusArt(e.status)}>{t(`erhebungsstatus.${e.status}` as Schluessel)}</Abzeichen>
            <span className="aufzaehlung">
              <span>{t(`methode.${e.method}` as Schluessel)}</span>
              <span>{t(`plan.${e.sampling_design}` as Schluessel)}</span>
              {e.start_date && (
                <span>
                  {e.end_date
                    ? t("allgemein.zeitraum", { von: datum(e.start_date), bis: datum(e.end_date) })
                    : t("allgemein.ab", { von: datum(e.start_date) })}
                </span>
              )}
            </span>
          </p>
        </div>
        <div className="reihe-eng">
          <Link className="knopf" data-art="zweit" to={`/erhebungen/${erhebungId}/auswertung`}>
            <ChartColumn aria-hidden="true" />
            {t("auswertung.titel")}
          </Link>
          {hatRolle("MANAGER") && (
            <Knopf
              art="zweit"
              symbol={<Share2 aria-hidden="true" />}
              aria-expanded={freigabeOffen}
              onClick={() => setzeFreigabeOffen(!freigabeOffen)}
            >
              {t("freigabe.knopf")}
            </Knopf>
          )}
          {offen && (
            <Link className="knopf" data-art="zweit" to={`/feld/${erhebungId}`}>
              <Smartphone aria-hidden="true" />
              {t("feld.oeffnen")}
            </Link>
          )}
          {offen && (
            <Knopf
              art={zeigeUpload ? "zweit" : "haupt"}
              symbol={<ImageUp aria-hidden="true" />}
              aria-expanded={zeigeUpload}
              onClick={() => setzeUploadOffen(!zeigeUpload)}
            >
              {t("upload.titel")}
            </Knopf>
          )}
        </div>
      </div>

      <dl className="kennzahlen" aria-label={t("erhebung.kennzahlen")}>
        <div>
          <dt>{t("erhebung.fotos")}</dt>
          <dd>{zahl(e.photos)}</dd>
        </div>
        <div>
          <dt>{t("erhebung.mitOrt")}</dt>
          <dd>{daten ? `${zahl(daten.photos.features.length)} / ${zahl(alleFotos.length)}` : "…"}</dd>
        </div>
        <div>
          <dt>{t("erhebung.probeflaechen")}</dt>
          <dd>{zahl(e.plots)}</dd>
        </div>
        <div>
          <dt>{t("erhebung.aufnahmezeitraum")}</dt>
          <dd data-text={von && bis ? undefined : ""}>
            {von && bis
              ? datum(von) === datum(bis)
                ? datum(von)
                : t("allgemein.zeitraum", { von: datum(von), bis: datum(bis) })
              : t("allgemein.unbekannt")}
          </dd>
        </div>
        <div>
          <dt>{t("erhebung.kameras")}</dt>
          <dd data-text={kameras.length ? undefined : ""}>{kameras.length ? kameras.join(", ") : t("erhebung.kameraUnbekannt")}</dd>
        </div>
      </dl>

      {freigabeOffen && hatRolle("MANAGER") && (
        <section className="tafel" aria-label={t("freigabe.titel")}>
          <Freigabe erhebungId={erhebungId} />
        </section>
      )}

      {zeigeUpload && projekt.data && (
        <section className="tafel" aria-label={t("upload.titel")}>
          <Upload
            projektId={projektId}
            erhebungId={erhebungId}
            lizenz={projekt.data.default_license as Lizenz}
            urheber=""
            beginnt={() => setzeUploadOffen(true)}
            fertig={() => void client.invalidateQueries({ queryKey: ["erhebung", erhebungId] })}
          />
        </section>
      )}

      {alleFotos.length === 0 && !karte.isPending && !daten?.plots.features.length ? (
        <LeerZustand
          symbol={<ImageUp aria-hidden="true" />}
          titel={t("erhebung.keineFotos")}
          text={offen ? t("erhebung.keineFotosText") : t("erhebung.abgeschlossen")}
        />
      ) : (
        <>
          {filter}
          <Reiter
            beschriftung={t("erhebung.ansicht")}
            aktiv={ansicht}
            wechsel={setzeAnsicht}
            eintraege={[
              { id: "karte", titel: t("ansicht.karte"), inhalt: kartenInhalt },
              { id: "liste", titel: t("ansicht.liste"), inhalt: listenInhalt },
            ]}
          />
        </>
      )}
    </div>
  );
}
