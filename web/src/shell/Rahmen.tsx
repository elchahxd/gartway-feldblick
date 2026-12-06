import { useQuery } from "@tanstack/react-query";
import {
  Braces,
  ChartNoAxesCombined,
  ChevronsLeft,
  ChevronsRight,
  CircleHelp,
  ClipboardCheck,
  FolderOpen,
  LogOut,
  Palette,
  Server,
  UserRound,
  WifiOff,
} from "lucide-react";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { Link, Outlet, ScrollRestoration, useLocation, useMatches } from "react-router";
import { api } from "../api/client";
import { bandText, useInstanz, useSitzung, type Rolle } from "../api/sitzung";
import { useSprache, type Schluessel } from "../i18n";
import { bereitIn } from "../components/bereit";
import { usePfad } from "./Pfad";

/* Neutrales Signet: Bildausschnitt mit Halm. Ein eingestelltes Logo ersetzt es. */
export function Signet({ logo }: { logo?: string | null }) {
  if (logo) {
    return <img src={`data:image/svg+xml;utf8,${encodeURIComponent(logo)}`} alt="" width={24} height={24} />;
  }
  return (
    <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        d="M3 8V4.5A1.5 1.5 0 0 1 4.5 3H8M16 3h3.5A1.5 1.5 0 0 1 21 4.5V8M21 16v3.5a1.5 1.5 0 0 1-1.5 1.5H16M8 21H4.5A1.5 1.5 0 0 1 3 19.5V16"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
      <path
        d="M12 18v-6m0 0c0-2.4 1.4-4.3 3.6-5-.2 2.6-1.6 4.4-3.6 5Zm0 1.5c-.2-1.9-1.3-3.3-3.1-3.8.1 2 1.2 3.4 3.1 3.8Z"
        stroke="var(--akzent)"
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

interface NaviEintrag {
  pfad: string;
  text: Schluessel;
  symbol: ReactNode;
  rolle: Rolle;
  /** Weitere Pfade, unter denen der Eintrag als aktuell gilt. */
  auch?: string[];
}

const NAVI: NaviEintrag[] = [
  {
    pfad: "/projekte",
    text: "navi.projekte",
    symbol: <FolderOpen aria-hidden="true" />,
    rolle: "CONTRIBUTOR",
    // Erhebungen, Fotos und Auswertungen liegen unterhalb eines Projekts.
    auch: ["/erhebungen/", "/fotos/"],
  },
  { pfad: "/begutachtung", text: "navi.begutachtung", symbol: <ClipboardCheck aria-hidden="true" />, rolle: "REVIEWER" },
  { pfad: "/qualitaet", text: "navi.qualitaet", symbol: <ChartNoAxesCombined aria-hidden="true" />, rolle: "CONTRIBUTOR" },
  { pfad: "/betrieb", text: "navi.betrieb", symbol: <Server aria-hidden="true" />, rolle: "ADMIN" },
];

const NAVI_FUSS: NaviEintrag[] = [
  { pfad: "/entwickler", text: "navi.schnittstelle", symbol: <Braces aria-hidden="true" />, rolle: "CONTRIBUTOR" },
  { pfad: "/hilfe/unsicherheit", text: "navi.hilfe", symbol: <CircleHelp aria-hidden="true" />, rolle: "CONTRIBUTOR" },
  { pfad: "/gestaltung", text: "navi.gestaltung", symbol: <Palette aria-hidden="true" />, rolle: "ADMIN" },
];

interface GpuAnzeige {
  state: "ungesteuert" | "aus" | "startet" | "bereit" | "arbeitet" | "gesperrt";
  queued: number;
  running: number;
  expected_ready_at: string | null;
}

function GpuAnzeiger() {
  const { t, zeit, zahl } = useSprache();
  const verwaltung = useSitzung().hatRolle("ADMIN");
  const abfrage = useQuery({
    queryKey: ["gpu-anzeige"],
    queryFn: () => api<GpuAnzeige>("/api/v1/interface/gpu"),
    refetchInterval: 10_000,
  });
  if (!abfrage.data) return null;
  const gpu = abfrage.data;
  const zustand = t(`gpu.${gpu.state}`);
  // Bezugszeit ist der Abruf. Die Anzeige fragt alle zehn Sekunden neu.
  const erwartet = (ziel: string) => {
    const dauer = bereitIn(ziel, abfrage.dataUpdatedAt, t, zahl);
    return dauer ? t("gpu.erwartetIn", { dauer }) : t("gpu.erwartet", { zeit: zeit(ziel) });
  };
  const details = [
    gpu.queued ? t("gpu.warten", { anzahl: gpu.queued }) : null,
    gpu.expected_ready_at ? erwartet(gpu.expected_ready_at) : null,
  ]
    .filter(Boolean)
    .join(", ");
  const inhalt = (
    <>
      <span className="gpu-punkt" aria-hidden="true" />
      <span>
        {t("gpu.titel")} <strong>{zustand}</strong>
        {details && <span className="gpu-details">, {details}</span>}
      </span>
    </>
  );
  if (verwaltung) {
    return (
      <Link className="gpu-anzeige" data-zustand={gpu.state} to="/betrieb/gpu" title={t("gpu.zumBetrieb")}>
        {inhalt}
      </Link>
    );
  }
  return (
    <span className="gpu-anzeige" data-zustand={gpu.state} role="status">
      {inhalt}
    </span>
  );
}

export function Sprachwahl() {
  const { t, sprache, setzeSprache } = useSprache();
  return (
    <div className="sprachwahl" role="group" aria-label={t("kopf.sprache")}>
      {(["de", "en"] as const).map((s) => (
        <button
          key={s}
          type="button"
          lang={s}
          aria-pressed={sprache === s}
          onClick={() => setzeSprache(s)}
        >
          {s.toUpperCase()}
        </button>
      ))}
    </div>
  );
}

function Kontomenue() {
  const { t } = useSprache();
  const { konto, abmelden, hatRolle } = useSitzung();
  const [offen, setzeOffen] = useState(false);
  const bereich = useRef<HTMLDivElement>(null);
  const listeId = useId();
  useEffect(() => {
    if (!offen) return;
    const schliessen = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent && e.key !== "Escape") return;
      if (e instanceof MouseEvent && bereich.current?.contains(e.target as Node)) return;
      setzeOffen(false);
    };
    document.addEventListener("mousedown", schliessen);
    document.addEventListener("keydown", schliessen);
    return () => {
      document.removeEventListener("mousedown", schliessen);
      document.removeEventListener("keydown", schliessen);
    };
  }, [offen]);
  if (!konto) return null;
  return (
    <div className="menue" ref={bereich}>
      <button
        type="button"
        className="knopf"
        data-art="leise"
        aria-expanded={offen}
        aria-controls={listeId}
        aria-label={`${t("kopf.konto")} ${konto.display_name}`}
        onClick={() => setzeOffen((o) => !o)}
      >
        <UserRound aria-hidden="true" />
        <span className="kopf-konto">{konto.display_name}</span>
      </button>
      {offen && (
        <div className="menue-liste" id={listeId}>
          <div className="menue-kopf">
            <strong>{konto.display_name}</strong>
            <span>{konto.email}</span>
            <span>
              {t("kopf.rollen")}: {konto.roles.map((r) => t(`rolle.${r}`)).join(", ")}
            </span>
          </div>
          {/* Am Telefon fehlt der Fuß der Navigation, seine Einträge stehen dann hier. */}
          {NAVI_FUSS.filter((e) => hatRolle(e.rolle)).map((e) => (
            <Link key={e.pfad} to={e.pfad} className="menue-eintrag menue-telefon" onClick={() => setzeOffen(false)}>
              {e.symbol}
              {t(e.text)}
            </Link>
          ))}
          <button type="button" className="menue-eintrag" onClick={() => void abmelden()}>
            <LogOut aria-hidden="true" />
            {t("kopf.abmelden")}
          </button>
        </div>
      )}
    </div>
  );
}

/* Pfad aus den Titeln der Routen und den Namen, die die Seiten anmelden. */
function Brotkrumen({ name }: { name: string }) {
  const { t } = useSprache();
  const treffer = useMatches();
  const dynamisch = usePfad();
  const fest = treffer
    .map((m) => m.handle as { titel?: Schluessel; ziel?: string } | undefined)
    .filter((h): h is { titel: Schluessel; ziel?: string } => Boolean(h?.titel))
    .map((h) => ({ text: t(h.titel), ziel: h.ziel }));
  const teile = [...fest, ...dynamisch];
  return (
    <nav className="kopf-pfad" aria-label={t("kopf.pfad")}>
      <ol>
        <li>{name}</li>
        {teile.map((teil, i) => {
          const letzter = i === teile.length - 1;
          return (
            <li key={`${teil.text}-${i}`} aria-current={letzter ? "page" : undefined}>
              {teil.ziel && !letzter ? <Link to={teil.ziel}>{teil.text}</Link> : teil.text}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

const EINGEKLAPPT = "feldblick.navi";

/*
 * Ohne eigene Wahl startet die Navigation unter 1440 Pixeln eingeklappt, damit Fotos mehr Fläche
 * haben. In Foto- und Begutachtungsansicht ist sie dann immer eingeklappt, dort steht das Foto im
 * Mittelpunkt.
 */
const BILDSEITE = /^\/(fotos|begutachtung\/[^/]+\/[^/]+)\//;

function eigeneWahl(): string | null {
  try {
    return window.localStorage.getItem(EINGEKLAPPT);
  } catch {
    return null;
  }
}

function gespeichertEingeklappt(pfad: string): boolean {
  const wahl = eigeneWahl();
  return wahl === null ? window.innerWidth < 1440 || BILDSEITE.test(pfad) : wahl === "1";
}

export function Anwendungsrahmen() {
  const { t, sprache } = useSprache();
  const { hatRolle } = useSitzung();
  const instanz = useInstanz();
  const ort = useLocation();
  const inhalt = useRef<HTMLElement>(null);
  const [eingeklappt, setzeEingeklappt] = useState(() => gespeichertEingeklappt(ort.pathname));
  // Ohne eigene Wahl folgt die Navigation der Fensterbreite und der Seite, auch wenn sich diese ändern.
  useEffect(() => {
    const schmal = window.matchMedia("(width < 1440px)");
    const folgen = () => {
      if (eigeneWahl() === null) setzeEingeklappt(gespeichertEingeklappt(ort.pathname));
    };
    folgen();
    schmal.addEventListener("change", folgen);
    return () => schmal.removeEventListener("change", folgen);
  }, [ort.pathname]);
  // Kopfzeile und Navigation schließen unter den Hinweisbändern an. Deren Höhe hängt von Text und
  // Breite ab und steht deshalb gemessen in --band.
  const baender = useRef<HTMLDivElement>(null);
  const band = bandText(instanz.data, sprache);
  const mitBand = Boolean(band || instanz.data?.offline);
  useEffect(() => {
    const element = baender.current;
    const wurzel = document.documentElement;
    if (!element || typeof ResizeObserver === "undefined") return;
    const messen = () => wurzel.style.setProperty("--band", `${element.offsetHeight}px`);
    messen();
    const beobachter = new ResizeObserver(messen);
    beobachter.observe(element);
    return () => {
      beobachter.disconnect();
      wurzel.style.removeProperty("--band");
    };
  }, [mitBand]);
  const erster = useRef(true);
  useEffect(() => {
    if (erster.current) {
      erster.current = false;
      return;
    }
    inhalt.current?.focus({ preventScroll: true });
  }, [ort.pathname]);
  const umschalten = () => {
    setzeEingeklappt((alt) => {
      try {
        window.localStorage.setItem(EINGEKLAPPT, alt ? "0" : "1");
      } catch {
        /* Die Wahl gilt dann nur bis zum Neuladen. */
      }
      return !alt;
    });
  };
  const name = instanz.data?.instance_name ?? "Feldblick";
  const verweis = (e: NaviEintrag) => {
    const pfad = ort.pathname;
    const aktuell =
      pfad === e.pfad || pfad.startsWith(`${e.pfad}/`) || (e.auch?.some((p) => pfad.startsWith(p)) ?? false);
    return (
      <li key={e.pfad}>
        <Link
          to={e.pfad}
          className="navi-verweis"
          title={eingeklappt ? t(e.text) : undefined}
          aria-current={aktuell ? "page" : undefined}
        >
          {e.symbol}
          <span className="navi-text">{t(e.text)}</span>
        </Link>
      </li>
    );
  };
  return (
    <div className="rahmen" data-eingeklappt={eingeklappt || undefined}>
      <a className="sprungmarke" href="#inhalt">
        {t("app.sprungmarke")}
      </a>
      {mitBand && instanz.data && (
        <div className="baender" ref={baender}>
          {band && (
            <section className="hinweisband" aria-label={t("hinweisband.titel")}>
              {band}
            </section>
          )}
          {instanz.data.offline && (
            <section className="hinweisband" data-art="offline" aria-label={t("offline.titel")}>
              <WifiOff aria-hidden="true" />
              <span>{t("offline.text")}</span>
              {hatRolle("ADMIN") && <Link to="/betrieb/dienste">{t("offline.verwalten")}</Link>}
            </section>
          )}
        </div>
      )}
      <nav className="navi" aria-label={t("navi.titel")}>
        <Link to="/" className="navi-marke">
          <Signet logo={instanz.data?.logo_svg} />
          <span className="navi-text">{name}</span>
        </Link>
        <ul className="navi-liste">{NAVI.filter((e) => hatRolle(e.rolle)).map(verweis)}</ul>
        <div className="navi-fuss">
          <ul className="navi-liste">{NAVI_FUSS.filter((e) => hatRolle(e.rolle)).map(verweis)}</ul>
          <button
            type="button"
            className="navi-verweis navi-umschalter"
            onClick={umschalten}
            aria-expanded={!eingeklappt}
          >
            {eingeklappt ? <ChevronsRight aria-hidden="true" /> : <ChevronsLeft aria-hidden="true" />}
            <span className="navi-text">{eingeklappt ? t("navi.ausklappen") : t("navi.einklappen")}</span>
          </button>
        </div>
      </nav>
      <header className="kopf">
        <Brotkrumen name={name} />
        <div className="kopf-rechts">
          <GpuAnzeiger />
          <Sprachwahl />
          <Kontomenue />
        </div>
      </header>
      <main className="inhalt" id="inhalt" ref={inhalt} tabIndex={-1}>
        <ScrollRestoration />
        <Outlet />
      </main>
    </div>
  );
}
