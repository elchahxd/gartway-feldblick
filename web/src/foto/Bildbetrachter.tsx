import OpenSeadragon from "openseadragon";
import { Crop, Home, Keyboard, Layers, Minus, Plus, SplitSquareHorizontal, X } from "lucide-react";
import { useCallback, useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Knopf } from "../components/Grundbausteine";
import { Betrachterrahmen } from "../components/Rahmen";
import { useSprache } from "../i18n";
import type { FotoDaten, Region } from "./typen";

/*
 * Bildbetrachter auf dem Lichttisch. Das Foto liegt als Kachelpyramide oder als einzelnes Bild
 * in OpenSeadragon. Merkmalskarten und Clusterkarte liegen als Bildschichten darüber, Markierungen
 * als eine SVG-Schicht in Bildpixeln. Beide wandern mit Zoom und Verschiebung mit.
 *
 * Der Vergleich zeigt links vom Regler die gewählte Schicht, rechts das Foto. Ein Rahmen, mit der
 * Maus aufgezogen oder als sichtbarer Ausschnitt übernommen, startet die Artbestimmung für den
 * Ausschnitt. Tastenkürzel gelten, solange der Fokus im Betrachter liegt.
 */

export interface Bildschicht {
  id: string;
  name: string;
  url: string;
  sichtbar: boolean;
  deckkraft: number;
  /* Clusterkarten zeigen Pixel ohne Glättung, damit keine Mischfarben entstehen. */
  pixelig?: boolean;
  /* Legende im Vergleich, etwa die Farben der Cluster. */
  legende?: { farbe: string; text: string }[];
  /* Erklärung, wenn die Farben keine feste Bedeutung haben. */
  hinweis?: string;
}

export interface Rahmenmarke {
  id: string;
  box: [number, number, number, number];
  farbe: string;
  titel: string;
  gestrichelt?: boolean;
  schwach?: boolean;
  /* In der Begutachtung gewählt, wird hervorgehoben. */
  gewaehlt?: boolean;
}

/* Beschriftungen der Auswahl, wenn der Rahmen nicht der Artbestimmung dient. */
export interface AuswahlTexte {
  knopf: string;
  anwenden: string;
  hilfe: string;
}

/* Eintrag der Rahmenlegende. Gestrichelt steht für Markierungen unter 50 %. */
export interface Rahmenlegende {
  farbe: string;
  text: string;
  gestrichelt?: boolean;
}

export interface Markenschicht {
  id: string;
  name: string;
  sichtbar: boolean;
  deckkraft: number;
  marken: Rahmenmarke[];
  /** Farben der Rahmen mit ihrer Bedeutung, für die Legende in der Leiste. */
  legende?: Rahmenlegende[];
}

export interface Vergleich {
  schicht: string | null;
  anteil: number;
}

type Quelle = Parameters<OpenSeadragon.Viewer["open"]>[0];

function bildquelle(foto: FotoDaten): string | Quelle {
  if (foto.has_tiles) return `/api/v1/photos/${foto.id}/pyramid`;
  return { type: "image", url: `/api/v1/photos/${foto.id}/image/gross`, buildPyramid: true } as unknown as Quelle;
}

/* Die Pyramide kommt als JSON im Deep-Zoom-Format und braucht die Adresse der Kacheln. */
function kachelquelle(foto: FotoDaten, beschreibung: { Image: Record<string, unknown> }) {
  return { Image: { ...beschreibung.Image, Url: `/api/v1/photos/${foto.id}/tiles/` } };
}

function begrenzt(region: Region, foto: FotoDaten): Region | null {
  const x0 = Math.max(0, Math.min(region.x0, region.x1));
  const y0 = Math.max(0, Math.min(region.y0, region.y1));
  const x1 = Math.min(foto.width, Math.max(region.x0, region.x1));
  const y1 = Math.min(foto.height, Math.max(region.y0, region.y1));
  if (x1 - x0 < 16 || y1 - y0 < 16) return null;
  return { x0: Math.round(x0), y0: Math.round(y0), x1: Math.round(x1), y1: Math.round(y1) };
}

export function Bildbetrachter({
  foto,
  schichten,
  marken,
  vergleich,
  setzeVergleich,
  umschalten,
  auswahlAktiv,
  setzeAuswahlAktiv,
  bestimmen,
  bestimmtGerade,
  hoehe,
  werkzeuge,
  auswahlTexte,
}: {
  foto: FotoDaten;
  schichten: Bildschicht[];
  marken: Markenschicht[];
  vergleich: Vergleich;
  setzeVergleich: (v: Vergleich) => void;
  umschalten: (id: string) => void;
  auswahlAktiv: boolean;
  setzeAuswahlAktiv: (an: boolean) => void;
  bestimmen: (region: Region) => void;
  bestimmtGerade: boolean;
  hoehe: number | string;
  werkzeuge?: ReactNode;
  auswahlTexte?: AuswahlTexte;
}) {
  const { t, prozent, zahl } = useSprache();
  // Jede sichtbare Farbe der Rahmen steht einmal in der Legende, gleich in welchem Reiter.
  const legende = marken
    .filter((m) => m.sichtbar && m.marken.length > 0)
    .flatMap((m) => m.legende ?? [])
    .filter((e, i, alle) => alle.findIndex((x) => x.farbe === e.farbe && x.text === e.text) === i);
  const buehne = useRef<HTMLDivElement>(null);
  const viewerRef = useRef<OpenSeadragon.Viewer | null>(null);
  const [schicht, setzeSchicht] = useState<HTMLDivElement | null>(null);
  const [bereit, setzeBereit] = useState(false);
  const [fehler, setzeFehler] = useState(false);
  const [region, setzeRegion] = useState<Region | null>(null);
  const [kuerzelOffen, setzeKuerzelOffen] = useState(false);
  const [ebenenOffen, setzeEbenenOffen] = useState(false);
  const ebenenId = useId();
  const start = useRef<{ x: number; y: number } | null>(null);
  const kuerzelId = useId();
  const verhaeltnis = foto.height / foto.width;
  const ganzesBild = useRef(true);

  /* Betrachter einmal je Foto anlegen. */
  useEffect(() => {
    const element = buehne.current;
    if (!element) return;
    let aufgegeben = false;
    const viewer = OpenSeadragon({
      element,
      showNavigationControl: false,
      drawer: "canvas",
      crossOriginPolicy: false,
      loadTilesWithAjax: true,
      ajaxWithCredentials: true,
      visibilityRatio: 0.6,
      minZoomImageRatio: 0.8,
      maxZoomPixelRatio: 4,
      animationTime: 0.4,
      gestureSettingsMouse: { clickToZoom: false, dblClickToZoom: true, scrollToZoom: true },
      keyboardNavEnabled: true,
    });
    viewerRef.current = viewer;
    const huelle = document.createElement("div");
    huelle.className = "bild-schichten";
    viewer.addHandler("open", () => {
      if (aufgegeben) return;
      viewer.addOverlay({ element: huelle, location: new OpenSeadragon.Rect(0, 0, 1, verhaeltnis) });
      setzeSchicht(huelle);
      setzeBereit(true);
    });
    viewer.addHandler("open-failed", () => setzeFehler(true));
    // Ändert sich die Größe der Bühne, bleibt das Bild ganz sichtbar, solange niemand vergrößert
    // oder verschoben hat. Maßgeblich ist die Bedienung, nicht ein Vergleich der Zoomstufen, der
    // während einer Größenänderung kurz nicht stimmt.
    ganzesBild.current = true;
    const bedient = () => {
      ganzesBild.current = false;
    };
    viewer.addHandler("canvas-scroll", bedient);
    viewer.addHandler("canvas-drag", bedient);
    viewer.addHandler("canvas-pinch", bedient);
    viewer.addHandler("canvas-double-click", bedient);
    viewer.addHandler("canvas-key", bedient);
    viewer.addHandler("resize", () => {
      if (ganzesBild.current) viewer.viewport.goHome(true);
    });
    const quelle = bildquelle(foto);
    if (typeof quelle === "string") {
      fetch(quelle, { credentials: "same-origin" })
        .then((antwort) => (antwort.ok ? antwort.json() : Promise.reject(new Error(String(antwort.status)))))
        .then((beschreibung: { Image: Record<string, unknown> }) => {
          if (!aufgegeben) viewer.open(kachelquelle(foto, beschreibung) as unknown as Quelle);
        })
        .catch(() => setzeFehler(true));
    } else {
      viewer.open(quelle);
    }
    const leinwand = element.querySelector<HTMLElement>(".openseadragon-canvas");
    leinwand?.setAttribute("role", "application");
    leinwand?.setAttribute("aria-label", t("foto.leinwand"));
    return () => {
      aufgegeben = true;
      viewer.destroy();
      viewerRef.current = null;
      setzeSchicht(null);
      setzeBereit(false);
    };
    // Sprache und Texte ändern das Bild nicht, der Betrachter bleibt bestehen.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [foto.id, foto.has_tiles, verhaeltnis]);

  /* Rahmen mit der Maus aufziehen, solange die Auswahl aktiv ist. */
  useEffect(() => {
    const viewer = viewerRef.current;
    if (!viewer || !bereit) return;
    viewer.setMouseNavEnabled(!auswahlAktiv);
    if (!auswahlAktiv) return;
    const tracker = new OpenSeadragon.MouseTracker({
      element: viewer.canvas,
      pressHandler: (e) => {
        const p = viewer.viewport.viewerElementToImageCoordinates(e.position as OpenSeadragon.Point);
        start.current = { x: p.x, y: p.y };
        setzeRegion(null);
      },
      dragHandler: (e) => {
        if (!start.current) return;
        const p = viewer.viewport.viewerElementToImageCoordinates(e.position as OpenSeadragon.Point);
        setzeRegion({ x0: start.current.x, y0: start.current.y, x1: p.x, y1: p.y });
      },
      releaseHandler: () => {
        start.current = null;
        setzeRegion((r) => (r ? begrenzt(r, foto) : null));
      },
    });
    return () => {
      tracker.destroy();
      viewer.setMouseNavEnabled(true);
    };
  }, [auswahlAktiv, bereit, foto]);

  /* Ein Rahmen gilt nur, solange die Auswahl aktiv ist. */
  const auswahlRahmen = auswahlAktiv ? region : null;
  const auswahlSetzen = (an: boolean) => {
    setzeRegion(null);
    setzeAuswahlAktiv(an);
  };
  // Nach dem Übernehmen ist der Rahmen verbraucht. Bleibt die Auswahl offen, beginnt der nächste neu.
  const anwenden = (rahmen: Region) => {
    bestimmen(rahmen);
    setzeRegion(null);
  };

  const zoomen = (faktor: number) => {
    const viewer = viewerRef.current;
    ganzesBild.current = false;
    if (viewer) viewer.viewport.zoomBy(faktor).applyConstraints();
  };
  const heim = () => {
    ganzesBild.current = true;
    viewerRef.current?.viewport.goHome();
  };

  const sichtbarerAusschnitt = useCallback(() => {
    const viewer = viewerRef.current;
    if (!viewer) return;
    const r = viewer.viewport.viewportToImageRectangle(viewer.viewport.getBounds(true));
    const neu = begrenzt({ x0: r.x, y0: r.y, x1: r.x + r.width, y1: r.y + r.height }, foto);
    setzeAuswahlAktiv(true);
    setzeRegion(neu);
  }, [foto, setzeAuswahlAktiv]);

  const vergleichbar = schichten.filter((s) => s.url);
  const vergleichsSchicht = vergleich.schicht ? schichten.find((s) => s.id === vergleich.schicht) : undefined;

  const tasten = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.target instanceof HTMLInputElement || e.target instanceof HTMLSelectElement || e.altKey || e.ctrlKey || e.metaKey) return;
    const nummer = Number(e.key);
    const alle = [...schichten.map((s) => s.id), ...marken.map((m) => m.id)];
    if (nummer >= 1 && nummer <= alle.length) {
      umschalten(alle[nummer - 1] as string);
      e.preventDefault();
    } else if (e.key === "v" && vergleichbar.length) {
      setzeVergleich({ ...vergleich, schicht: vergleich.schicht ? null : (vergleichbar[0]?.id ?? null) });
      e.preventDefault();
    } else if ((e.key === "[" || e.key === "]") && vergleich.schicht) {
      const schritt = e.key === "[" ? -0.05 : 0.05;
      setzeVergleich({ ...vergleich, anteil: Math.min(1, Math.max(0, vergleich.anteil + schritt)) });
      e.preventDefault();
    } else if (e.key === "b") {
      sichtbarerAusschnitt();
      e.preventDefault();
    } else if (e.key === "Enter" && auswahlRahmen && !bestimmtGerade) {
      anwenden(auswahlRahmen);
      e.preventDefault();
    } else if (e.key === "Escape" && auswahlAktiv) {
      auswahlSetzen(false);
      e.preventDefault();
    } else if (e.key === "e" && werkzeuge) {
      setzeEbenenOffen((o) => !o);
      e.preventDefault();
    } else if (e.key === "?") {
      setzeKuerzelOffen((o) => !o);
      e.preventDefault();
    }
  };

  const ebenenInhalt = schicht
    ? createPortal(
        <>
          {schichten
            .filter((s) => s.sichtbar || s.id === vergleich.schicht)
            .map((s) => (
              <img
                key={s.id}
                src={s.url}
                alt=""
                className="bild-schicht"
                data-pixelig={s.pixelig || undefined}
                data-schicht={s.id}
                draggable={false}
                style={{
                  opacity: s.id === vergleich.schicht ? 1 : s.deckkraft,
                  clipPath:
                    s.id === vergleich.schicht ? `inset(0 ${(1 - vergleich.anteil) * 100}% 0 0)` : undefined,
                }}
              />
            ))}
          <svg
            className="bild-marken"
            viewBox={`0 0 ${foto.width} ${foto.height}`}
            preserveAspectRatio="none"
            aria-hidden="true"
          >
            {marken
              .filter((m) => m.sichtbar)
              .map((m) => (
                <g key={m.id} data-marken={m.id} style={{ opacity: m.deckkraft }}>
                  {m.marken.map((b) => {
                    const lage = {
                      x: b.box[0],
                      y: b.box[1],
                      width: Math.max(b.box[2] - b.box[0], 1),
                      height: Math.max(b.box[3] - b.box[1], 1),
                    };
                    // Ein dunkler Saum unter dem farbigen Rahmen hält die Markierung auf jedem Bildinhalt sichtbar.
                    return (
                      <g key={b.id}>
                        <rect
                          className="bild-marken-saum"
                          {...lage}
                          data-schwach={b.schwach || undefined}
                          data-gewaehlt={b.gewaehlt || undefined}
                        />
                        <rect
                          {...lage}
                          stroke={b.farbe}
                          data-gestrichelt={b.gestrichelt || undefined}
                          data-schwach={b.schwach || undefined}
                          data-gewaehlt={b.gewaehlt || undefined}
                        >
                          <title>{b.titel}</title>
                        </rect>
                      </g>
                    );
                  })}
                </g>
              ))}
            {auswahlRahmen && (
              <rect
                className="bild-auswahl"
                x={Math.min(auswahlRahmen.x0, auswahlRahmen.x1)}
                y={Math.min(auswahlRahmen.y0, auswahlRahmen.y1)}
                width={Math.abs(auswahlRahmen.x1 - auswahlRahmen.x0)}
                height={Math.abs(auswahlRahmen.y1 - auswahlRahmen.y0)}
              />
            )}
          </svg>
          {vergleich.schicht && (
            <div className="bild-trenner" style={{ left: `${vergleich.anteil * 100}%` }} aria-hidden="true">
              <span>{vergleichsSchicht?.name}</span>
              <span>{t("foto.schicht.original")}</span>
            </div>
          )}
        </>,
        schicht,
      )
    : null;

  return (
    <div className="bildbetrachter" onKeyDown={tasten} data-bereit={bereit ? "ja" : undefined}>
      <Betrachterrahmen
        beschriftung={t("foto.betrachter", { datei: foto.file_name })}
        hoehe={hoehe}
        leiste={
          <>
            <Knopf art="leise" groesse="klein" nurSymbol onClick={() => zoomen(1.4)} symbol={<Plus aria-hidden="true" />}>
              {t("foto.zoomRein")}
            </Knopf>
            <Knopf art="leise" groesse="klein" nurSymbol onClick={() => zoomen(1 / 1.4)} symbol={<Minus aria-hidden="true" />}>
              {t("foto.zoomRaus")}
            </Knopf>
            <Knopf art="leise" groesse="klein" nurSymbol onClick={heim} symbol={<Home aria-hidden="true" />}>
              {t("foto.ganzesBild")}
            </Knopf>
            <span className="leiste-trenner" aria-hidden="true" />
            <Knopf
              art="leise"
              groesse="klein"
              symbol={<Layers aria-hidden="true" />}
              title={t("foto.ebenen")}
              aria-expanded={ebenenOffen}
              aria-controls={ebenenId}
              disabled={!werkzeuge}
              onClick={() => setzeEbenenOffen((o) => !o)}
            >
              <span className="leiste-text">{t("foto.ebenen")}</span>
            </Knopf>
            <Knopf
              art="leise"
              groesse="klein"
              symbol={<SplitSquareHorizontal aria-hidden="true" />}
              title={t("foto.vergleich")}
              aria-pressed={Boolean(vergleich.schicht)}
              disabled={!vergleichbar.length}
              onClick={() =>
                setzeVergleich({ ...vergleich, schicht: vergleich.schicht ? null : (vergleichbar[0]?.id ?? null) })
              }
            >
              <span className="leiste-text">{t("foto.vergleich")}</span>
            </Knopf>
            <Knopf
              art="leise"
              groesse="klein"
              symbol={<Crop aria-hidden="true" />}
              title={auswahlTexte?.knopf ?? t("foto.ausschnitt")}
              aria-pressed={auswahlAktiv}
              onClick={() => auswahlSetzen(!auswahlAktiv)}
            >
              <span className="leiste-text">{auswahlTexte?.knopf ?? t("foto.ausschnitt")}</span>
            </Knopf>
            <Knopf
              art="leise"
              groesse="klein"
              nurSymbol
              symbol={<Keyboard aria-hidden="true" />}
              data-tastatur=""
              aria-expanded={kuerzelOffen}
              aria-controls={kuerzelId}
              onClick={() => setzeKuerzelOffen((o) => !o)}
            >
              {t("foto.kuerzel")}
            </Knopf>
          </>
        }
        hinweis={
          <>
            {legende.length > 0 && (
              <span className="betrachter-legende" aria-label={t("foto.rahmenLegende")}>
                {legende.map((e) => (
                  <span key={`${e.farbe}-${e.text}`} className="betrachter-legende-eintrag">
                    <span
                      className="betrachter-legende-rahmen"
                      data-gestrichelt={e.gestrichelt || undefined}
                      style={{ borderColor: e.farbe }}
                      aria-hidden="true"
                    />
                    {e.text}
                  </span>
                ))}
              </span>
            )}
            {/* Mit Legende bleibt die Leiste einzeilig, die Bildgröße tritt dann zurück. */}
            {legende.length === 0 && (
              <span className="betrachter-massstab">{t("foto.massstab", { breite: zahl(foto.width), hoehe: zahl(foto.height) })}</span>
            )}
          </>
        }
      >
        <div ref={buehne} className="bild-buehne" />
        {!bereit && !fehler && <div className="bild-laedt" aria-hidden="true" />}
        {fehler && (
          <p className="bild-fehler" role="alert">
            {t("foto.bildFehler")}
          </p>
        )}
        {ebenenInhalt}
        {werkzeuge && ebenenOffen && (
          <div className="bild-werkzeuge" id={ebenenId}>
            {werkzeuge}
          </div>
        )}
        {kuerzelOffen && (
          <div className="bild-kuerzel" id={kuerzelId} role="note" aria-label={t("foto.kuerzel")}>
            <dl>
              <div><dt><kbd>1</kbd> … <kbd>{schichten.length + marken.length}</kbd></dt><dd>{t("foto.kuerzel.schichten")}</dd></div>
              <div><dt><kbd>E</kbd></dt><dd>{t("foto.kuerzel.ebenen")}</dd></div>
              <div><dt><kbd>V</kbd></dt><dd>{t("foto.kuerzel.vergleich")}</dd></div>
              <div><dt><kbd>[</kbd> <kbd>]</kbd></dt><dd>{t("foto.kuerzel.regler")}</dd></div>
              <div><dt><kbd>B</kbd></dt><dd>{t("foto.kuerzel.ausschnitt")}</dd></div>
              <div><dt><kbd>Enter</kbd></dt><dd>{t("foto.kuerzel.bestimmen")}</dd></div>
              <div><dt><kbd>W</kbd> <kbd>A</kbd> <kbd>S</kbd> <kbd>D</kbd></dt><dd>{t("foto.kuerzel.verschieben")}</dd></div>
              <div><dt><kbd>+</kbd> <kbd>-</kbd> <kbd>0</kbd></dt><dd>{t("foto.kuerzel.zoom")}</dd></div>
            </dl>
            <Knopf art="leise" groesse="klein" nurSymbol symbol={<X aria-hidden="true" />} onClick={() => setzeKuerzelOffen(false)}>
              {t("aktion.schliessen")}
            </Knopf>
          </div>
        )}
      </Betrachterrahmen>
      <div className="bild-steuerung">
        {/* Der Regler liegt über die volle Breite des Bildes, damit sein Griff unter der Trennlinie steht. */}
        {vergleich.schicht && (
          <label className="bild-regler">
            <span className="nur-vorleser">{t("foto.reglerName")}</span>
            <input
              type="range"
              min={0}
              max={100}
              value={Math.round(vergleich.anteil * 100)}
              aria-valuetext={t("foto.reglerWert", { anteil: prozent(vergleich.anteil) })}
              style={{ "--anteil": `${vergleich.anteil * 100}%` } as React.CSSProperties}
              onChange={(e) => setzeVergleich({ ...vergleich, anteil: Number(e.target.value) / 100 })}
            />
          </label>
        )}
        {vergleich.schicht && (
          <div className="bild-vergleich">
            <label className="feld-klein">
              <span>{t("foto.vergleichMit")}</span>
              <select
                className="eingabe"
                value={vergleich.schicht}
                onChange={(e) => setzeVergleich({ ...vergleich, schicht: e.target.value })}
              >
                {vergleichbar.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </label>
            {vergleichsSchicht?.legende && (
              <ul className="bild-legende" aria-label={t("foto.legende", { schicht: vergleichsSchicht.name })}>
                {vergleichsSchicht.legende.map((eintrag) => (
                  <li key={eintrag.text}>
                    <span className="bild-legende-farbe" style={{ background: eintrag.farbe }} aria-hidden="true" />
                    {eintrag.text}
                  </li>
                ))}
              </ul>
            )}
            {vergleichsSchicht?.hinweis && <p className="bild-legende-hinweis">{vergleichsSchicht.hinweis}</p>}
          </div>
        )}
        {auswahlAktiv && (
          <div className="bild-auswahl-leiste" role="group" aria-label={auswahlTexte?.knopf ?? t("foto.ausschnitt")}>
            <p>
              {auswahlRahmen
                ? t("foto.ausschnittGewaehlt", { breite: zahl(auswahlRahmen.x1 - auswahlRahmen.x0), hoehe: zahl(auswahlRahmen.y1 - auswahlRahmen.y0) })
                : (auswahlTexte?.hilfe ?? t("foto.ausschnittHilfe"))}
            </p>
            <Knopf art="leise" groesse="klein" onClick={sichtbarerAusschnitt}>
              {t("foto.sichtbarerAusschnitt")}
            </Knopf>
            <Knopf
              art="haupt"
              groesse="klein"
              disabled={!auswahlRahmen}
              laedt={bestimmtGerade}
              onClick={() => auswahlRahmen && anwenden(auswahlRahmen)}
            >
              {auswahlTexte?.anwenden ?? t("foto.ausschnittBestimmen")}
            </Knopf>
            <Knopf art="leise" groesse="klein" onClick={() => auswahlSetzen(false)}>
              {t("aktion.abbrechen")}
            </Knopf>
          </div>
        )}
      </div>
    </div>
  );
}
