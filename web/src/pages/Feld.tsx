import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Camera,
  ChevronRight,
  CircleAlert,
  CircleCheck,
  CircleDashed,
  Clock,
  Copy,
  Crosshair,
  LoaderCircle,
  LocateOff,
  RotateCw,
  Trash2,
  Wifi,
  WifiOff,
} from "lucide-react";
import { useCallback, useEffect, useId, useMemo, useState, type ReactNode } from "react";
import { Link, Navigate, useLocation, useParams } from "react-router";
import { api, ApiFehler } from "../api/client";
import { useSitzung } from "../api/sitzung";
import { Auswahl, Knopf, Meldung, Textfeld } from "../components/Grundbausteine";
import { FehlerZustand, LeerZustand, Skelett } from "../components/Zustaende";
import { LIZENZEN, type Lizenz } from "../erhebung/Upload";
import { abstaende, zuordnung, type Abstand, type Flaechen, type Zuordnung } from "../feld/geo";
import { BEREICH, useFeldInstallation } from "../feld/installation";
import { vorratAblegen, vorratLesen } from "../feld/speicher";
import { useOrtung, type Ortung } from "../feld/useOrtung";
import { useWarteschlange, type Erledigt, type Schlange } from "../feld/useWarteschlange";
import { ortFuerAufnahme, type Auftrag } from "../feld/warteschlange";
import { useSprache, type Schluessel } from "../i18n";
import { Signet } from "../shell/Rahmen";

/*
 * Feldmodus: Fotos auf der Probefläche aufnehmen, mit Ort und Genauigkeit aus der Ortung des
 * Geräts. Aufnahmen gehen zuerst in die Warteschlange im Gerät und von dort zum Server, sobald
 * eine Verbindung besteht. Der Feldmodus hat einen eigenen schlanken Rahmen mit großen
 * Bedienflächen und öffnet über den Service Worker auch ohne Verbindung.
 */

interface ProjektKurz {
  id: string;
  name: string;
  default_license: string;
}

interface ErhebungKurz {
  id: string;
  project_id: string;
  name: string;
  status: "PLANNED" | "RUNNING" | "CLOSED";
  plots: number;
  photos: number;
}

type MitStand<T> = T & { stand: string; ausVorrat: boolean };

const KONTO = "feldblick.feld.konto";
const ANGABEN = "feldblick.feld.angaben";

function gespeichert(schluessel: string): string | null {
  try {
    return window.localStorage.getItem(schluessel);
  } catch {
    return null;
  }
}

/* Das zuletzt angemeldete Konto gilt ohne Verbindung für neue Aufnahmen. */
function letztesKonto(): { id: string | null; name: string } {
  try {
    const wert = JSON.parse(gespeichert(KONTO) ?? "null") as { id?: string; name?: string } | null;
    return { id: wert?.id ?? null, name: wert?.name ?? "" };
  } catch {
    return { id: null, name: "" };
  }
}

function speichern(schluessel: string, wert: string): void {
  try {
    window.localStorage.setItem(schluessel, wert);
  } catch {
    /* Ohne Speicher gelten die Angaben nur bis zum Schließen. */
  }
}

/* Lädt aus dem Netz und legt das Ergebnis im Gerät ab. Ohne Verbindung gilt der letzte Stand. */
async function mitVorrat<T extends object>(schluessel: string, laden: () => Promise<T>): Promise<MitStand<T>> {
  try {
    const eintrag = { ...(await laden()), stand: new Date().toISOString() };
    await vorratAblegen(schluessel, eintrag).catch(() => undefined);
    return { ...eintrag, ausVorrat: false };
  } catch (fehler) {
    if (fehler instanceof ApiFehler && fehler.status === 0) {
      const vorrat = await vorratLesen<T & { stand: string }>(schluessel).catch(() => undefined);
      if (vorrat) return { ...vorrat, ausVorrat: true };
    }
    throw fehler;
  }
}

function useOnline(): boolean {
  const [online, setzeOnline] = useState(() => navigator.onLine);
  useEffect(() => {
    const an = () => setzeOnline(true);
    const aus = () => setzeOnline(false);
    window.addEventListener("online", an);
    window.addEventListener("offline", aus);
    return () => {
      window.removeEventListener("online", an);
      window.removeEventListener("offline", aus);
    };
  }, []);
  return online;
}

/* --- Rahmen ------------------------------------------------------------------------------ */

function FeldRahmen({
  titel,
  unterzeile,
  zurueck,
  online,
  children,
}: {
  titel: string;
  unterzeile?: string;
  zurueck?: { ziel: string; text: string };
  online: boolean;
  children: ReactNode;
}) {
  const { t } = useSprache();
  return (
    <div className="feldmodus">
      <a className="sprungmarke" href="#inhalt">
        {t("app.sprungmarke")}
      </a>
      <header className="feldmodus-kopf">
        {zurueck && (
          <Link className="feldmodus-zurueck" to={zurueck.ziel}>
            <ArrowLeft aria-hidden="true" />
            <span className="nur-vorleser">{zurueck.text}</span>
          </Link>
        )}
        <div className="feldmodus-kopf-titel">
          <p className="feldmodus-kopf-bereich">
            <Signet />
            {t("feld.titel")}
          </p>
          <h1>{titel}</h1>
          {unterzeile && <p className="feldmodus-kopf-unterzeile">{unterzeile}</p>}
        </div>
        <span className="feldmodus-netz" data-online={online ? "ja" : "nein"} role="status">
          {online ? <Wifi aria-hidden="true" /> : <WifiOff aria-hidden="true" />}
          {online ? t("feld.online") : t("feld.offline")}
        </span>
      </header>
      <main id="inhalt" className="feldmodus-inhalt" tabIndex={-1}>
        {children}
      </main>
    </div>
  );
}

/* Ohne Verbindung öffnet der Feldmodus mit dem letzten Stand, auch wenn offen ist, ob die
 * Sitzung noch gilt. Hochgeladen wird erst wieder mit bestätigter Sitzung. */
export function FeldZugang({ children }: { children: ReactNode }) {
  const { konto, laedt, offline } = useSitzung();
  const client = useQueryClient();
  const ort = useLocation();
  useFeldInstallation();
  useEffect(() => {
    if (konto) speichern(KONTO, JSON.stringify({ id: konto.id, name: konto.display_name }));
  }, [konto]);
  // Kommt die Verbindung zurück, gelten Sitzung und Angaben neu.
  useEffect(() => {
    const wieder = () => {
      void client.invalidateQueries({ queryKey: ["konto"] });
      void client.invalidateQueries({ queryKey: ["feld"] });
    };
    window.addEventListener("online", wieder);
    return () => window.removeEventListener("online", wieder);
  }, [client]);
  if (konto || offline) return <>{children}</>;
  if (laedt) {
    return (
      <div className="feldmodus" aria-busy="true">
        <div className="feldmodus-inhalt">
          <Skelett zeilen={4} hoehe={48} />
        </div>
      </div>
    );
  }
  return <Navigate to="/anmelden" replace state={{ von: ort.pathname + ort.search }} />;
}

/* --- Auswahl der Erhebung ------------------------------------------------------------------ */

type ErhebungMitProjekt = ErhebungKurz & { projekt: string };

async function ladeErhebungen(): Promise<{ erhebungen: ErhebungMitProjekt[] }> {
  const projekte = await api<ProjektKurz[]>("/api/v1/projects");
  const listen = await Promise.all(
    projekte.map(async (p) =>
      (await api<ErhebungKurz[]>(`/api/v1/projects/${p.id}/surveys`))
        .filter((e) => e.status !== "CLOSED")
        .map((e) => ({ id: e.id, project_id: e.project_id, name: e.name, status: e.status, plots: e.plots, photos: e.photos, projekt: p.name })),
    ),
  );
  return { erhebungen: listen.flat() };
}

export function FeldStart() {
  const { t, zahl, datumZeit } = useSprache();
  const ort = useLocation();
  const online = useOnline();
  const daten = useQuery({
    queryKey: ["feld", "erhebungen"],
    queryFn: () => mitVorrat("erhebungen", ladeErhebungen),
    networkMode: "always",
    retry: false,
  });
  if (ort.pathname === "/feld") return <Navigate to={BEREICH} replace />;
  return (
    <FeldRahmen titel={t("feld.startTitel")} online={online}>
      {daten.isPending ? (
        <Skelett zeilen={4} hoehe={64} />
      ) : daten.isError ? (
        <FehlerZustand fehler={daten.error} erneut={() => void daten.refetch()} />
      ) : (
        <>
          {daten.data.ausVorrat && (
            <Meldung art="hinweis">{t("feld.vorrat", { zeit: datumZeit(daten.data.stand) })}</Meldung>
          )}
          {daten.data.erhebungen.length === 0 ? (
            <LeerZustand
              titel={t("feld.keineErhebung")}
              text={t("feld.keineErhebungText")}
              aktion={<Link to="/projekte">{t("feld.zurAnwendung")}</Link>}
            />
          ) : (
            <ul className="feldmodus-erhebungen">
              {daten.data.erhebungen.map((e) => (
                <li key={e.id}>
                  <Link className="feldmodus-erhebung" to={`${BEREICH}${e.id}`}>
                    <span className="feldmodus-erhebung-text">
                      <span className="feldmodus-erhebung-name">{e.name}</span>
                      <span className="feldmodus-erhebung-angaben">
                        {t("feld.erhebungAngaben", { projekt: e.projekt, flaechen: zahl(e.plots), fotos: zahl(e.photos) })}
                      </span>
                    </span>
                    <ChevronRight aria-hidden="true" />
                  </Link>
                </li>
              ))}
            </ul>
          )}
          <p className="feldmodus-fuss">
            <Link to="/projekte">{t("feld.zurAnwendung")}</Link>
          </p>
        </>
      )}
    </FeldRahmen>
  );
}

/* --- Aufnahme in einer Erhebung ------------------------------------------------------------ */

interface ErhebungsDaten {
  erhebung: ErhebungKurz;
  projekt: ProjektKurz;
  flaechen: Flaechen;
}

async function ladeErhebung(id: string): Promise<ErhebungsDaten> {
  const [erhebung, flaechen] = await Promise.all([
    api<ErhebungKurz>(`/api/v1/surveys/${id}`),
    api<Flaechen>(`/api/v1/surveys/${id}/plots`),
  ]);
  const projekt = await api<ProjektKurz>(`/api/v1/projects/${erhebung.project_id}`);
  return {
    erhebung: { id: erhebung.id, project_id: erhebung.project_id, name: erhebung.name, status: erhebung.status, plots: erhebung.plots, photos: erhebung.photos },
    projekt: { id: projekt.id, name: projekt.name, default_license: projekt.default_license },
    flaechen,
  };
}

function meter(wert: number, zahl: (w: number, s?: number) => string): string {
  return wert < 10 ? zahl(wert, 1) : zahl(Math.round(wert));
}

function Standort({ ortung, lage, zuordnungJetzt }: { ortung: Ortung; lage: Abstand[] | null; zuordnungJetzt: Zuordnung | null }) {
  const { t, zahl } = useSprache();
  const titelId = useId();
  let zeile: ReactNode = null;
  if (ortung.zustand === "bereit" && lage && zuordnungJetzt) {
    if (!lage.length) zeile = t("feld.keineFlaechen");
    else if (zuordnungJetzt.art === "darin") zeile = t("feld.inFlaeche", { code: zuordnungJetzt.flaeche.code });
    else if (zuordnungJetzt.art === "puffer")
      zeile = t(zuordnungJetzt.mehrdeutig ? "feld.imPufferMehrdeutig" : "feld.imPuffer", {
        code: zuordnungJetzt.flaeche.code,
        abstand: meter(zuordnungJetzt.flaeche.meter, zahl),
      });
    else if (zuordnungJetzt.naechste)
      zeile = t("feld.ausserhalb", { code: zuordnungJetzt.naechste.code, abstand: meter(zuordnungJetzt.naechste.meter, zahl) });
  }
  const genauigkeit = ortung.ort?.genauigkeit ?? null;
  return (
    <section className="feldmodus-tafel feldmodus-standort" aria-labelledby={titelId}>
      <h2 id={titelId}>{t("feld.standort")}</h2>
      {ortung.zustand === "bereit" ? (
        <>
          <p className="feldmodus-standort-wert">
            <Crosshair aria-hidden="true" />
            {genauigkeit === null ? t("feld.genauigkeitUnbekannt") : t("feld.genauigkeit", { wert: meter(genauigkeit, zahl) })}
          </p>
          {zeile && <p className="feldmodus-standort-zuordnung">{zeile}</p>}
          {genauigkeit !== null && genauigkeit > 30 && <Meldung art="warnung">{t("feld.ungenau")}</Meldung>}
        </>
      ) : ortung.zustand === "sucht" ? (
        <p className="feldmodus-standort-wert" aria-busy="true">
          <LoaderCircle aria-hidden="true" className="drehend" />
          {t("feld.ortungLaeuft")}
        </p>
      ) : (
        <p className="feldmodus-standort-wert">
          <LocateOff aria-hidden="true" />
          {t(ortung.zustand === "verweigert" ? "feld.ortungVerweigert" : "feld.ortungFehlt")}
        </p>
      )}
    </section>
  );
}

function Vorschau({ datei }: { datei: Blob }) {
  const adresse = useMemo(() => URL.createObjectURL(datei), [datei]);
  useEffect(() => () => URL.revokeObjectURL(adresse), [adresse]);
  return <img className="feldmodus-vorschau" src={adresse} alt="" width={64} height={64} />;
}

function AuftragsZeile({
  auftrag,
  schlange,
  flaechenCode,
  kontoId,
}: {
  auftrag: Auftrag;
  schlange: Schlange;
  flaechenCode: (id: string | null) => string | null;
  kontoId: string | null;
}) {
  const { t, sprache, zeit, zahl, prozent } = useSprache();
  const [sicher, setzeSicher] = useState(false);
  const aktiv = schlange.aktiv?.id === auftrag.id ? schlange.aktiv : null;
  const code = flaechenCode(auftrag.flaecheId);
  const angaben = [
    zeit(auftrag.aufgenommen),
    auftrag.ort
      ? auftrag.ort.genauigkeit === null
        ? t("feld.mitOrt")
        : t("feld.genauigkeit", { wert: meter(auftrag.ort.genauigkeit, zahl) })
      : t("feld.ohneOrt"),
    code ? t("feld.flaecheGewaehlt", { code }) : null,
  ].filter(Boolean);
  let status: ReactNode;
  if (aktiv) {
    status = (
      <>
        <LoaderCircle aria-hidden="true" className="drehend" />
        {aktiv.anteil >= 1 ? t("feld.verarbeitet") : t("feld.laedt", { anteil: prozent(aktiv.anteil) })}
      </>
    );
  } else if (auftrag.zustand === "fehler") {
    status = (
      <>
        <CircleAlert aria-hidden="true" />
        {auftrag.meldung?.[sprache] ?? t("feld.abgelehnt")}
      </>
    );
  } else if (auftrag.kontoId !== kontoId) {
    status = (
      <>
        <Clock aria-hidden="true" />
        {t("feld.anderesKonto")}
      </>
    );
  } else if (!schlange.online) {
    status = (
      <>
        <WifiOff aria-hidden="true" />
        {t("feld.wartetVerbindung")}
      </>
    );
  } else if (auftrag.versuche > 0) {
    status = (
      <>
        <RotateCw aria-hidden="true" />
        {t("feld.naechsterVersuch", { zeit: zeit(new Date(auftrag.naechsterVersuch)) })}
      </>
    );
  } else {
    status = (
      <>
        <Clock aria-hidden="true" />
        {t("feld.wartet")}
      </>
    );
  }
  return (
    <li className="feldmodus-auftrag" data-zustand={aktiv ? "laedt" : auftrag.zustand}>
      <Vorschau datei={auftrag.datei} />
      <div className="feldmodus-auftrag-text">
        <p className="feldmodus-auftrag-name">{auftrag.name}</p>
        <p className="feldmodus-auftrag-angaben">{angaben.join(" · ")}</p>
        <p className="feldmodus-auftrag-status">{status}</p>
        {aktiv && (
          <progress
            className="upload-balken"
            max={1}
            value={aktiv.anteil >= 1 ? undefined : aktiv.anteil}
            aria-label={t("upload.fortschritt", { datei: auftrag.name })}
          />
        )}
        {!aktiv && (
          <div className="feldmodus-auftrag-aktionen">
            {auftrag.zustand === "fehler" && (
              <Knopf symbol={<RotateCw aria-hidden="true" />} onClick={() => void schlange.erneut(auftrag.id)}>
                {t("zustand.erneut")}
              </Knopf>
            )}
            <Knopf
              art={sicher ? "gefahr" : "leise"}
              symbol={<Trash2 aria-hidden="true" />}
              onClick={() => (sicher ? void schlange.verwerfen(auftrag.id) : setzeSicher(true))}
            >
              {sicher ? t("feld.wirklichVerwerfen") : t("feld.verwerfen")}
            </Knopf>
          </div>
        )}
      </div>
    </li>
  );
}

function ErledigtZeile({ eintrag, flaechenCode }: { eintrag: Erledigt; flaechenCode: (id: string | null) => string | null }) {
  const { t, sprache } = useSprache();
  const { ergebnis } = eintrag;
  const code = flaechenCode(eintrag.flaecheId);
  const symbol =
    ergebnis.status === "angenommen" ? (
      <CircleCheck aria-hidden="true" />
    ) : ergebnis.status === "dublette" ? (
      <Copy aria-hidden="true" />
    ) : (
      <CircleAlert aria-hidden="true" />
    );
  const text =
    ergebnis.status === "abgelehnt"
      ? (ergebnis.message?.[sprache] ?? t("upload.status.abgelehnt"))
      : t(ergebnis.status === "dublette" ? "feld.erledigtDublette" : "feld.erledigt", {
          flaeche: code ? t("feld.inFlaecheKurz", { code }) : t("feld.ohneFlaeche"),
        });
  const foto = ergebnis.photo_id ?? ergebnis.duplicate_of;
  return (
    <li className="feldmodus-erledigt-zeile" data-status={ergebnis.status}>
      {symbol}
      <span className="feldmodus-erledigt-name">{eintrag.name}</span>
      <span className="feldmodus-erledigt-text">{text}</span>
      {foto && <Link to={`/fotos/${foto}`}>{t("feld.ansehen")}</Link>}
    </li>
  );
}

export function FeldErhebung() {
  const { erhebungId = "" } = useParams();
  const { t, zahl, datumZeit } = useSprache();
  const { konto } = useSitzung();
  const client = useQueryClient();
  const ortung = useOrtung();
  const dateiId = useId();
  const schlangeId = useId();
  const flaechenId = useId();
  const daten = useQuery({
    queryKey: ["feld", "erhebung", erhebungId],
    queryFn: () => mitVorrat(`erhebung:${erhebungId}`, () => ladeErhebung(erhebungId)),
    networkMode: "always",
    retry: false,
  });
  const gesendet = useCallback(() => void client.invalidateQueries({ queryKey: ["feld", "erhebung", erhebungId] }), [client, erhebungId]);
  const schlange = useWarteschlange(konto?.id ?? null, gesendet);
  const zuletzt = letztesKonto();
  const kontoId = konto?.id ?? zuletzt.id;
  const [angaben, setzeAngaben] = useState<{ lizenz: Lizenz | null; urheber: string | null }>(() => {
    try {
      return JSON.parse(gespeichert(ANGABEN) ?? "null") ?? { lizenz: null, urheber: null };
    } catch {
      return { lizenz: null, urheber: null };
    }
  });
  const [flaecheWahl, setzeFlaecheWahl] = useState("");
  const [speicherFehler, setzeSpeicherFehler] = useState(false);

  const flaechen = daten.data?.flaechen;
  const lage = useMemo(() => (flaechen && ortung.ort ? abstaende(flaechen, ortung.ort) : null), [flaechen, ortung.ort]);
  const zuordnungJetzt = useMemo(() => (lage ? zuordnung(lage, ortung.ort?.genauigkeit ?? null) : null), [lage, ortung.ort]);

  const codeVon = useMemo(() => {
    const codes = new Map(flaechen?.features.map((f) => [String(f.id), f.properties.code]) ?? []);
    return (id: string | null) => (id ? (codes.get(id) ?? null) : null);
  }, [flaechen]);

  // Wartende Aufnahmen je Probefläche, von Hand gewählt oder nach dem Ort erwartet.
  const wartendJe = useMemo(() => {
    const zaehler = new Map<string, number>();
    if (!flaechen) return zaehler;
    for (const a of schlange.auftraege) {
      if (a.erhebungId !== erhebungId) continue;
      let id = a.flaecheId;
      if (!id && a.ort) {
        const erwartet = zuordnung(abstaende(flaechen, a.ort), a.ort.genauigkeit);
        id = erwartet.art === "ausserhalb" ? null : erwartet.flaeche.id;
      }
      if (id) zaehler.set(id, (zaehler.get(id) ?? 0) + 1);
    }
    return zaehler;
  }, [flaechen, schlange.auftraege, erhebungId]);

  if (daten.isPending) {
    return (
      <FeldRahmen titel={t("feld.titel")} online={schlange.online} zurueck={{ ziel: BEREICH, text: t("feld.zurStart") }}>
        <Skelett zeilen={1} hoehe={96} />
        <Skelett zeilen={3} hoehe={48} />
      </FeldRahmen>
    );
  }
  if (daten.isError) {
    return (
      <FeldRahmen titel={t("feld.titel")} online={schlange.online} zurueck={{ ziel: BEREICH, text: t("feld.zurStart") }}>
        <FehlerZustand fehler={daten.error} erneut={() => void daten.refetch()} />
      </FeldRahmen>
    );
  }

  const { erhebung, projekt, stand, ausVorrat } = daten.data;
  const lizenz = angaben.lizenz ?? (LIZENZEN.includes(projekt.default_license as Lizenz) ? (projekt.default_license as Lizenz) : "CC-BY-4.0");
  const urheber = angaben.urheber ?? konto?.display_name ?? zuletzt.name;
  const urheberFehlt = lizenz.startsWith("CC-BY") && !urheber.trim();
  const geschlossen = erhebung.status === "CLOSED";
  const hier = schlange.auftraege.filter((a) => a.erhebungId === erhebungId);
  const anderswo = schlange.auftraege.length - hier.length;
  const wartend = hier.filter((a) => a.zustand === "wartet").length;
  const erledigtHier = schlange.erledigt.filter((e) => hier.every((a) => a.id !== e.id));

  const angabenAendern = (neu: Partial<typeof angaben>) => {
    const gesamt = { lizenz, urheber, ...neu };
    setzeAngaben(gesamt);
    speichern(ANGABEN, JSON.stringify(gesamt));
  };

  const aufnehmen = async (dateien: File[]) => {
    setzeSpeicherFehler(false);
    for (const datei of dateien) {
      const jetzt = Date.now();
      try {
        await schlange.hinzufuegen({
          id: crypto.randomUUID(),
          kontoId,
          projektId: erhebung.project_id,
          erhebungId,
          erhebungName: erhebung.name,
          datei,
          name: datei.name || "foto.jpg",
          aufgenommen: new Date(jetzt).toISOString(),
          ort: ortFuerAufnahme(ortung.ort, jetzt),
          flaecheId: flaecheWahl || null,
          lizenz,
          urheber,
          zustand: "wartet",
          versuche: 0,
          naechsterVersuch: jetzt,
          meldung: null,
        });
      } catch {
        setzeSpeicherFehler(true);
      }
    }
  };

  const mitFoto = flaechen?.features.filter((f) => f.properties.photos > 0).length ?? 0;
  const reihenfolge: { id: string; code: string; meter: number | null; fotos: number }[] = (flaechen?.features ?? []).map((f) => ({
    id: String(f.id),
    code: f.properties.code,
    meter: lage?.find((a) => a.id === String(f.id))?.meter ?? null,
    fotos: f.properties.photos,
  }));
  reihenfolge.sort((a, b) => (a.meter ?? 0) - (b.meter ?? 0) || a.code.localeCompare(b.code, undefined, { numeric: true }));

  let schlangeText: string;
  if (schlange.aktiv && hier.some((a) => a.id === schlange.aktiv?.id)) schlangeText = t("feld.schlangeLaedt");
  else if (wartend === 0) schlangeText = hier.length ? t("feld.schlangeFehler") : t("feld.schlangeLeer");
  else if (!schlange.online) schlangeText = wartend === 1 ? t("feld.schlangeOfflineEins") : t("feld.schlangeOffline", { anzahl: zahl(wartend) });
  else schlangeText = wartend === 1 ? t("feld.schlangeWartetEins") : t("feld.schlangeWartet", { anzahl: zahl(wartend) });

  return (
    <FeldRahmen
      titel={erhebung.name}
      unterzeile={projekt.name}
      online={schlange.online}
      zurueck={{ ziel: BEREICH, text: t("feld.zurStart") }}
    >
      {ausVorrat && <Meldung art="hinweis">{t("feld.vorrat", { zeit: datumZeit(stand) })}</Meldung>}
      {geschlossen && <Meldung art="warnung">{t("feld.geschlossen")}</Meldung>}
      {schlange.anmeldungNoetig && (
        <Meldung
          art="warnung"
          titel={t("feld.anmeldungTitel")}
          aktion={
            <Link to="/anmelden" state={{ von: `${BEREICH}${erhebungId}` }}>
              {t("anmeldung.senden")}
            </Link>
          }
        >
          {t("feld.anmeldungText")}
        </Meldung>
      )}

      <Standort ortung={ortung} lage={lage} zuordnungJetzt={zuordnungJetzt} />

      <section className="feldmodus-tafel feldmodus-schlange" aria-labelledby={schlangeId}>
        <div className="feldmodus-tafel-kopf">
          <h2 id={schlangeId}>{t("feld.schlange")}</h2>
          {schlange.online && wartend > 0 && !schlange.aktiv && (
            <Knopf symbol={<RotateCw aria-hidden="true" />} onClick={schlange.jetztSenden}>
              {t("feld.jetztSenden")}
            </Knopf>
          )}
        </div>
        <p className="feldmodus-schlange-summe" aria-live="polite">
          {schlangeText}
        </p>
        {speicherFehler && <Meldung art="fehler">{t("feld.speicherFehler")}</Meldung>}
        {hier.length > 0 && (
          <ul className="feldmodus-auftraege">
            {hier.map((a) => (
              <AuftragsZeile key={a.id} auftrag={a} schlange={schlange} flaechenCode={codeVon} kontoId={kontoId} />
            ))}
          </ul>
        )}
        {anderswo > 0 && (
          <p className="feldmodus-hinweis">{anderswo === 1 ? t("feld.anderswoEins") : t("feld.anderswo", { anzahl: zahl(anderswo) })}</p>
        )}
        {erledigtHier.length > 0 && (
          <>
            <h3 className="feldmodus-unterkopf">{t("feld.erledigtTitel")}</h3>
            <ul className="feldmodus-erledigt">
              {erledigtHier.map((e) => (
                <ErledigtZeile key={e.id} eintrag={e} flaechenCode={codeVon} />
              ))}
            </ul>
          </>
        )}
      </section>

      <section className="feldmodus-tafel feldmodus-flaechen" aria-labelledby={flaechenId}>
        <h2 id={flaechenId}>{t("feld.flaechen")}</h2>
        {reihenfolge.length === 0 ? (
          <p className="feldmodus-hinweis">{t("feld.keineFlaechen")}</p>
        ) : (
          <>
            <p className="feldmodus-hinweis">
              {t("feld.flaechenSumme", { mit: zahl(mitFoto), alle: zahl(reihenfolge.length) })}
              {lage ? ` ${t("feld.flaechenNachAbstand")}` : ""}
            </p>
            <ul className="feldmodus-flaechen-liste">
              {reihenfolge.map((f) => {
                const wartet = wartendJe.get(f.id) ?? 0;
                const hierStehen = zuordnungJetzt?.art === "darin" && zuordnungJetzt.flaeche.id === f.id;
                return (
                  <li key={f.id} className="feldmodus-flaeche" data-fotos={f.fotos > 0 ? "ja" : "nein"} data-hier={hierStehen ? "ja" : undefined}>
                    <span className="feldmodus-flaeche-code">{f.code}</span>
                    <span className="feldmodus-flaeche-abstand">
                      {f.meter === null ? "" : f.meter === 0 ? t("feld.hier") : t("feld.meter", { wert: meter(f.meter, zahl) })}
                    </span>
                    <span className="feldmodus-flaeche-status">
                      {f.fotos > 0 ? (
                        <>
                          <CircleCheck aria-hidden="true" />
                          {f.fotos === 1 ? t("feld.einFoto") : t("feld.fotos", { anzahl: zahl(f.fotos) })}
                        </>
                      ) : wartet === 0 ? (
                        <>
                          <CircleDashed aria-hidden="true" />
                          {t("feld.ohneFoto")}
                        </>
                      ) : null}
                      {wartet > 0 && (
                        <span className="feldmodus-flaeche-wartet">
                          <Clock aria-hidden="true" />
                          {wartet === 1 ? t("feld.wartetEins") : t("feld.wartenMehr", { anzahl: zahl(wartet) })}
                        </span>
                      )}
                    </span>
                  </li>
                );
              })}
            </ul>
          </>
        )}
      </section>

      <details className="feldmodus-tafel feldmodus-angaben">
        <summary>{t("feld.angaben")}</summary>
        <div className="feldmodus-angaben-felder">
          <Auswahl
            beschriftung={t("feld.flaecheWahl")}
            hilfe={t("feld.flaecheWahlHilfe")}
            value={flaecheWahl}
            onChange={(e) => setzeFlaecheWahl(e.target.value)}
            optionen={[
              { wert: "", text: t("feld.flaecheAutomatisch") },
              ...[...(flaechen?.features ?? [])]
                .sort((a, b) => a.properties.code.localeCompare(b.properties.code, undefined, { numeric: true }))
                .map((f) => ({ wert: String(f.id), text: f.properties.code })),
            ]}
          />
          <Auswahl
            beschriftung={t("upload.lizenz")}
            value={lizenz}
            onChange={(e) => angabenAendern({ lizenz: e.target.value as Lizenz })}
            optionen={LIZENZEN.map((l) => ({ wert: l, text: t(`lizenz.${l}` as Schluessel) }))}
          />
          <Textfeld
            beschriftung={t(lizenz.startsWith("CC-BY") ? "upload.urheberPflicht" : "upload.urheber")}
            hilfe={t("upload.urheberHilfe")}
            fehler={urheberFehlt ? t("upload.urheberFehlt") : undefined}
            value={urheber}
            onChange={(e) => angabenAendern({ urheber: e.target.value })}
            maxLength={200}
          />
        </div>
      </details>

      <p className="feldmodus-fuss">
        <Link to={`/erhebungen/${erhebungId}`}>{t("feld.zurErhebung")}</Link>
      </p>

      <div className="feldmodus-ausloeser-leiste">
        <input
          id={dateiId}
          className="nur-vorleser datei-wahl"
          type="file"
          accept="image/jpeg,image/png,image/webp"
          capture="environment"
          disabled={urheberFehlt || geschlossen}
          onChange={(e) => {
            const dateien = Array.from(e.target.files ?? []);
            e.target.value = "";
            void aufnehmen(dateien);
          }}
        />
        <label
          className="knopf feldmodus-ausloeser"
          data-art="haupt"
          htmlFor={dateiId}
          aria-disabled={urheberFehlt || geschlossen || undefined}
        >
          <Camera aria-hidden="true" />
          {t("feld.aufnehmen")}
        </label>
        {urheberFehlt && <p className="feldmodus-ausloeser-hinweis">{t("feld.urheberFehlt")}</p>}
      </div>
    </FeldRahmen>
  );
}
