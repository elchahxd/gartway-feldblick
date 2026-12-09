import { X } from "lucide-react";
import { useEffect, useRef, type KeyboardEvent, type ReactNode } from "react";
import { Knopf } from "../components/Grundbausteine";
import { useSprache } from "../i18n";

/*
 * Auswahl der Merkmale eines Bündels, das sich durch Zoomen nicht teilen lässt, etwa Fotos mit
 * derselben Koordinate. Die Karte hält solche Punkte auf jeder Zoomstufe als Bündel zusammen,
 * damit keiner unbemerkt unter einem anderen liegt. Die Liste lässt sich ganz mit der Tastatur
 * bedienen. Pfeiltasten wechseln den Eintrag, die Eingabetaste wählt, Escape schließt.
 */

export interface Wahleintrag {
  schluessel: string;
  name: string;
  /** Adresse eines Vorschaubilds. */
  bild?: string;
  /** Weitere Angabe unter dem Namen, etwa der Status mit Symbol. */
  zusatz?: ReactNode;
}

export function Buendelwahl({
  titel,
  eintraege,
  markiert,
  waehlen,
  schliessen,
}: {
  titel: string;
  eintraege: Wahleintrag[];
  /** Schlüssel des Eintrags, der gerade gewählt ist. */
  markiert?: string | null;
  waehlen: (schluessel: string) => void;
  schliessen: () => void;
}) {
  const { t } = useSprache();
  const liste = useRef<HTMLUListElement>(null);

  // Beim Öffnen steht der Fokus auf dem gewählten Eintrag, sonst auf dem ersten.
  useEffect(() => {
    const knoepfe = Array.from(liste.current?.querySelectorAll<HTMLButtonElement>("button") ?? []);
    const start = knoepfe.find((k) => k.getAttribute("aria-current") === "true") ?? knoepfe[0];
    start?.focus({ preventScroll: true });
  }, []);

  const taste = (ereignis: KeyboardEvent<HTMLDivElement>) => {
    if (ereignis.key === "Escape") {
      ereignis.preventDefault();
      ereignis.stopPropagation();
      schliessen();
      return;
    }
    const knoepfe = Array.from(liste.current?.querySelectorAll<HTMLButtonElement>("button") ?? []);
    const stelle = knoepfe.findIndex((k) => k === document.activeElement);
    const ziel =
      ereignis.key === "ArrowDown"
        ? Math.min(stelle + 1, knoepfe.length - 1)
        : ereignis.key === "ArrowUp"
          ? Math.max(stelle - 1, 0)
          : ereignis.key === "Home"
            ? 0
            : ereignis.key === "End"
              ? knoepfe.length - 1
              : -1;
    if (ziel < 0) return;
    ereignis.preventDefault();
    knoepfe[ziel]?.focus();
  };

  return (
    // Die Tasten gelten den Einträgen der Liste, der Rahmen fängt sie nur gesammelt ab.
    <div className="karten-wahl" role="dialog" aria-label={titel} onKeyDown={taste}>
      <div className="karten-wahl-kopf">
        <h2 className="titel-klein">{titel}</h2>
        <Knopf art="leise" groesse="klein" nurSymbol symbol={<X aria-hidden="true" />} onClick={schliessen}>
          {t("aktion.schliessen")}
        </Knopf>
      </div>
      <ul ref={liste} className="karten-wahl-liste">
        {eintraege.map((eintrag) => (
          <li key={eintrag.schluessel}>
            <button
              type="button"
              className="karten-wahl-eintrag"
              aria-current={eintrag.schluessel === markiert ? "true" : undefined}
              onClick={() => waehlen(eintrag.schluessel)}
            >
              {eintrag.bild ? <img src={eintrag.bild} alt="" loading="lazy" /> : <span className="karten-wahl-ohne-bild" aria-hidden="true" />}
              <span className="karten-wahl-text">
                <span className="karten-wahl-name">{eintrag.name}</span>
                {eintrag.zusatz && <span className="karten-wahl-zusatz">{eintrag.zusatz}</span>}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
