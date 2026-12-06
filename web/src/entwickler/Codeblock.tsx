import { Check, Copy } from "lucide-react";
import { useMemo, type ReactNode } from "react";
import { Knopf } from "../components/Grundbausteine";
import { useKopieren } from "../components/kopieren";
import { useSprache } from "../i18n";
import { zerlegen } from "./beispiele";

/* Code auf dunklem Grund mit Hervorhebung und Knopf zum Kopieren. */
export function Codeblock({
  code,
  beschriftung,
  kopfzeile,
  fusszeile,
  id,
}: {
  code: string;
  beschriftung: string;
  kopfzeile?: ReactNode;
  fusszeile?: ReactNode;
  id?: string;
}) {
  const { t } = useSprache();
  const [stand, kopieren] = useKopieren();
  const teile = useMemo(() => zerlegen(code), [code]);
  return (
    <figure className="codeblock" id={id}>
      <div className="codeblock-kopf">
        <figcaption className="codeblock-titel">{beschriftung}</figcaption>
        <div className="codeblock-werkzeug">
          {kopfzeile}
          <Knopf
            art="leise"
            groesse="klein"
            className="knopf codeblock-kopieren"
            symbol={stand === "kopiert" ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
            onClick={() => kopieren(code)}
          >
            {stand === "kopiert" ? t("entwickler.kopiert") : t("entwickler.kopieren")}
          </Knopf>
        </div>
      </div>
      <pre tabIndex={0} aria-label={beschriftung}>
        <code>
          {teile.map((teil, index) =>
            teil.art === "text" ? teil.text : (
              <span key={index} className={`code-${teil.art}`}>
                {teil.text}
              </span>
            ),
          )}
        </code>
      </pre>
      {fusszeile && <div className="codeblock-fuss">{fusszeile}</div>}
      <p className="nur-vorleser" role="status">
        {stand === "kopiert" ? t("entwickler.kopiert") : stand === "fehler" ? t("entwickler.kopierenFehler") : ""}
      </p>
      {stand === "fehler" && <p className="codeblock-hinweis">{t("entwickler.kopierenFehler")}</p>}
    </figure>
  );
}
