import { AlertCircle, CheckCircle2, CircleAlert, CircleHelp, Cpu, Info, TriangleAlert, X } from "lucide-react";
import {
  cloneElement,
  useId,
  type ReactElement,
  type Ref,
  type ButtonHTMLAttributes,
  type ReactNode,
  type InputHTMLAttributes,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from "react";
import { useSprache } from "../i18n";

/* --- Schaltfläche ------------------------------------------------------------------------ */

export type KnopfArt = "haupt" | "zweit" | "leise" | "gefahr";

interface KnopfEigenschaften extends ButtonHTMLAttributes<HTMLButtonElement> {
  art?: KnopfArt;
  groesse?: "normal" | "klein";
  symbol?: ReactNode;
  laedt?: boolean;
  /* Nur ein Symbol, die Beschriftung geht an Vorleser und Tooltip. */
  nurSymbol?: boolean;
}

export function Knopf({
  art = "zweit",
  groesse = "normal",
  symbol,
  laedt = false,
  nurSymbol = false,
  children,
  type = "button",
  disabled,
  ...rest
}: KnopfEigenschaften) {
  return (
    <button
      type={type}
      className="knopf"
      data-art={art}
      data-groesse={groesse}
      data-nur-symbol={nurSymbol || undefined}
      aria-busy={laedt || undefined}
      disabled={disabled || laedt}
      {...rest}
    >
      {laedt ? <span className="knopf-dreher" aria-hidden="true" /> : symbol}
      {nurSymbol ? <span className="nur-vorleser">{children}</span> : children}
    </button>
  );
}

/* --- Felder ------------------------------------------------------------------------------ */

interface FeldRahmen {
  beschriftung: string;
  hilfe?: string;
  fehler?: string;
  children: (ids: { id: string; beschreibung?: string; ungueltig: boolean }) => ReactNode;
}

export function FeldRahmen({ beschriftung, hilfe, fehler, children }: FeldRahmen) {
  const id = useId();
  const hilfeId = hilfe ? `${id}-hilfe` : undefined;
  const fehlerId = fehler ? `${id}-fehler` : undefined;
  const beschreibung = [hilfeId, fehlerId].filter(Boolean).join(" ") || undefined;
  return (
    <div className="feld">
      <label className="feld-beschriftung" htmlFor={id}>
        {beschriftung}
      </label>
      {children({ id, beschreibung, ungueltig: Boolean(fehler) })}
      {hilfe && (
        <span className="feld-hilfe" id={hilfeId}>
          {hilfe}
        </span>
      )}
      {fehler && (
        <span className="feld-fehler" id={fehlerId}>
          <AlertCircle aria-hidden="true" />
          {fehler}
        </span>
      )}
    </div>
  );
}

type Gemeinsam = { beschriftung: string; hilfe?: string; fehler?: string };

export function Textfeld({
  beschriftung,
  hilfe,
  fehler,
  ref,
  ...rest
}: Gemeinsam & InputHTMLAttributes<HTMLInputElement> & { ref?: Ref<HTMLInputElement> }) {
  return (
    <FeldRahmen beschriftung={beschriftung} hilfe={hilfe} fehler={fehler}>
      {({ id, beschreibung, ungueltig }) => (
        <input
          ref={ref}
          id={id}
          className="eingabe"
          aria-describedby={beschreibung}
          aria-invalid={ungueltig || undefined}
          {...rest}
        />
      )}
    </FeldRahmen>
  );
}

export function Textbereich({
  beschriftung,
  hilfe,
  fehler,
  ref,
  ...rest
}: Gemeinsam & TextareaHTMLAttributes<HTMLTextAreaElement> & { ref?: Ref<HTMLTextAreaElement> }) {
  return (
    <FeldRahmen beschriftung={beschriftung} hilfe={hilfe} fehler={fehler}>
      {({ id, beschreibung, ungueltig }) => (
        <textarea
          ref={ref}
          id={id}
          className="eingabe"
          aria-describedby={beschreibung}
          aria-invalid={ungueltig || undefined}
          {...rest}
        />
      )}
    </FeldRahmen>
  );
}

export function Auswahl({
  beschriftung,
  hilfe,
  fehler,
  optionen,
  ...rest
}: Gemeinsam &
  SelectHTMLAttributes<HTMLSelectElement> & { optionen: { wert: string; text: string }[] }) {
  return (
    <FeldRahmen beschriftung={beschriftung} hilfe={hilfe} fehler={fehler}>
      {({ id, beschreibung, ungueltig }) => (
        <select
          id={id}
          className="eingabe"
          aria-describedby={beschreibung}
          aria-invalid={ungueltig || undefined}
          {...rest}
        >
          {optionen.map((o) => (
            <option key={o.wert} value={o.wert}>
              {o.text}
            </option>
          ))}
        </select>
      )}
    </FeldRahmen>
  );
}

export function Datumsfeld(props: Gemeinsam & InputHTMLAttributes<HTMLInputElement>) {
  return <Textfeld type="date" {...props} />;
}

export function Kontrollkasten({
  beschriftung,
  hilfe,
  ...rest
}: { beschriftung: string; hilfe?: string } & InputHTMLAttributes<HTMLInputElement>) {
  const hilfeId = useId();
  const kasten = (
    <label className="kontrollkasten">
      <input type="checkbox" aria-describedby={hilfe ? hilfeId : undefined} {...rest} />
      {beschriftung}
    </label>
  );
  if (!hilfe) return kasten;
  return (
    <div className="kontrollkasten-gruppe">
      {kasten}
      <p id={hilfeId} className="feld-hilfe">
        {hilfe}
      </p>
    </div>
  );
}

/* --- Statusmeldung ----------------------------------------------------------------------- */

export type MeldungsArt = "hinweis" | "erfolg" | "warnung" | "fehler";

const MELDUNGS_SYMBOL: Record<MeldungsArt, ReactNode> = {
  hinweis: <Info aria-hidden="true" />,
  erfolg: <CheckCircle2 aria-hidden="true" />,
  warnung: <TriangleAlert aria-hidden="true" />,
  fehler: <CircleAlert aria-hidden="true" />,
};

export function Meldung({
  art = "hinweis",
  titel,
  children,
  aktion,
  schliessen,
}: {
  art?: MeldungsArt;
  titel?: string;
  children?: ReactNode;
  aktion?: ReactNode;
  schliessen?: () => void;
}) {
  const { t } = useSprache();
  return (
    <div className="meldung" data-art={art} role={art === "fehler" ? "alert" : "status"}>
      {MELDUNGS_SYMBOL[art]}
      <div>
        {titel && <div className="meldung-titel">{titel}</div>}
        {children && <div className="meldung-text">{children}</div>}
        {aktion && <div className="meldung-aktion">{aktion}</div>}
      </div>
      {schliessen && (
        <Knopf art="leise" groesse="klein" nurSymbol symbol={<X />} onClick={schliessen}>
          {t("dialog.schliessen")}
        </Knopf>
      )}
    </div>
  );
}

/* --- Abzeichen, Chip, Tooltip ------------------------------------------------------------ */

export type AbzeichenArt = "neutral" | "erfolg" | "warnung" | "fehler" | "hinweis" | "unsicher" | "automatisch";

/* Status steht nie allein in Farbe, jede Art trägt ihr Symbol. */
const ABZEICHEN_SYMBOL: Partial<Record<AbzeichenArt, ReactNode>> = {
  erfolg: <CheckCircle2 aria-hidden="true" />,
  warnung: <TriangleAlert aria-hidden="true" />,
  fehler: <AlertCircle aria-hidden="true" />,
  hinweis: <Info aria-hidden="true" />,
  unsicher: <CircleHelp aria-hidden="true" />,
  automatisch: <Cpu aria-hidden="true" />,
};

export function Abzeichen({
  art = "neutral",
  symbol,
  children,
}: {
  art?: AbzeichenArt;
  symbol?: ReactNode;
  children: ReactNode;
}) {
  return (
    <span className="abzeichen" data-art={art}>
      {symbol ?? ABZEICHEN_SYMBOL[art]}
      {children}
    </span>
  );
}

export function Chip({
  gedrueckt,
  symbol,
  children,
  ...rest
}: { gedrueckt?: boolean; symbol?: ReactNode } & ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button type="button" className="chip" aria-pressed={gedrueckt} {...rest}>
      {symbol}
      {children}
    </button>
  );
}

/* Kurzer Hinweis beim Überfahren und beim Fokus. Das Kind erhält aria-describedby. */
export function Tooltip({
  text,
  children,
}: {
  text: string;
  children: ReactElement<{ "aria-describedby"?: string }>;
}) {
  const id = useId();
  return (
    <span className="tooltip-anker">
      {cloneElement(children, { "aria-describedby": id })}
      <span role="tooltip" id={id} className="tooltip">
        {text}
      </span>
    </span>
  );
}
