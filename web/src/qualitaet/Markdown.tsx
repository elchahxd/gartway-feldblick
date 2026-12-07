import { Fragment, type ReactNode } from "react";
import { Link } from "react-router";

/*
 * Darstellung der Dokumente unter docs/ (Datenblätter, Berichte, Reifegrad). Der Renderer
 * kennt Überschriften, Absätze, Listen, Tabellen, Codeblöcke, Zitate, Bilder und Verweise.
 * Er baut React-Elemente und setzt nie HTML aus Text. Kommentare im Markdown entfallen.
 */

type Block =
  | { art: "ueberschrift"; ebene: number; text: string }
  | { art: "absatz"; text: string }
  | { art: "liste"; geordnet: boolean; punkte: string[] }
  | { art: "tabelle"; kopf: string[]; zeilen: string[][]; rechts: boolean[] }
  | { art: "code"; sprache: string; text: string }
  | { art: "zitat"; text: string }
  | { art: "linie" };

const LISTE = /^(\s*)([-*]|\d+\.)\s+(.*)$/;

function zellen(zeile: string): string[] {
  return zeile
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split(/(?<!\\)\|/)
    .map((z) => z.trim().replace(/\\\|/g, "|"));
}

export function zerlegeMarkdown(text: string): Block[] {
  const zeilen = text.replace(/<!--[\s\S]*?-->/g, "").split("\n");
  const bloecke: Block[] = [];
  let i = 0;
  while (i < zeilen.length) {
    const zeile = zeilen[i] ?? "";
    if (!zeile.trim()) {
      i += 1;
      continue;
    }
    const zaun = /^```(\w*)/.exec(zeile);
    if (zaun) {
      const inhalt: string[] = [];
      i += 1;
      while (i < zeilen.length && !(zeilen[i] ?? "").startsWith("```")) {
        inhalt.push(zeilen[i] ?? "");
        i += 1;
      }
      bloecke.push({ art: "code", sprache: zaun[1] ?? "", text: inhalt.join("\n") });
      i += 1;
      continue;
    }
    const kopf = /^(#{1,6})\s+(.*)$/.exec(zeile);
    if (kopf) {
      bloecke.push({ art: "ueberschrift", ebene: kopf[1]?.length ?? 1, text: kopf[2] ?? "" });
      i += 1;
      continue;
    }
    if (/^(-{3,}|\*{3,})\s*$/.test(zeile)) {
      bloecke.push({ art: "linie" });
      i += 1;
      continue;
    }
    if (zeile.trim().startsWith("|") && /^\s*\|?\s*:?-{3,}/.test(zeilen[i + 1] ?? "")) {
      const trenner = zellen(zeilen[i + 1] ?? "");
      const tabelle: Block = {
        art: "tabelle",
        kopf: zellen(zeile),
        zeilen: [],
        rechts: trenner.map((z) => z.endsWith(":") && !z.startsWith(":")),
      };
      i += 2;
      while (i < zeilen.length && (zeilen[i] ?? "").trim().startsWith("|")) {
        tabelle.zeilen.push(zellen(zeilen[i] ?? ""));
        i += 1;
      }
      bloecke.push(tabelle);
      continue;
    }
    if (zeile.startsWith(">")) {
      const inhalt: string[] = [];
      while (i < zeilen.length && (zeilen[i] ?? "").startsWith(">")) {
        inhalt.push((zeilen[i] ?? "").replace(/^>\s?/, ""));
        i += 1;
      }
      bloecke.push({ art: "zitat", text: inhalt.join(" ") });
      continue;
    }
    const punkt = LISTE.exec(zeile);
    if (punkt) {
      const geordnet = /\d/.test(punkt[2] ?? "");
      const punkte: string[] = [];
      while (i < zeilen.length) {
        const aktuell = zeilen[i] ?? "";
        const treffer = LISTE.exec(aktuell);
        if (treffer) punkte.push(treffer[3] ?? "");
        else if (aktuell.trim() && /^\s+/.test(aktuell) && punkte.length) punkte[punkte.length - 1] += ` ${aktuell.trim()}`;
        else break;
        i += 1;
      }
      bloecke.push({ art: "liste", geordnet, punkte });
      continue;
    }
    const absatz: string[] = [];
    while (i < zeilen.length) {
      const aktuell = zeilen[i] ?? "";
      // Eine Zeile mit „|“ ohne Tabellenkopf beginnt keinen eigenen Block und bleibt im Absatz.
      const beginnt = /^(#{1,6}\s|```|>|\|)/.test(aktuell) || LISTE.test(aktuell);
      if (!aktuell.trim() || (beginnt && absatz.length > 0)) break;
      absatz.push(aktuell.trim());
      i += 1;
    }
    bloecke.push({ art: "absatz", text: absatz.join(" ") });
  }
  return bloecke;
}

/* Relativer Verweis im Dokument, aufgelöst gegen den Ordner des Dokuments. */
export function aufloesen(basis: string, ziel: string): string {
  if (/^[a-z]+:/i.test(ziel) || ziel.startsWith("/") || ziel.startsWith("#")) return ziel;
  const teile = basis.split("/").slice(0, -1);
  for (const stueck of ziel.split("/")) {
    if (stueck === "..") teile.pop();
    else if (stueck && stueck !== ".") teile.push(stueck);
  }
  return teile.join("/");
}

const INLINE = /(`[^`]+`)|(!\[[^\]]*\]\([^)\s]+\))|(\[[^\]]+\]\([^)\s]+\))|(\*\*[^*]+\*\*)|(\*[^*\s][^*]*\*|_[^_\s][^_]*_)/g;

export function Inline({ text, pfad }: { text: string; pfad: string }) {
  const teile: ReactNode[] = [];
  let stelle = 0;
  for (const treffer of text.matchAll(INLINE)) {
    const index = treffer.index ?? 0;
    if (index > stelle) teile.push(text.slice(stelle, index));
    const [ganz, code, bild, verweis, fett] = treffer;
    if (code) teile.push(<code key={index}>{code.slice(1, -1)}</code>);
    else if (bild) {
      const [, alt = "", ziel = ""] = /!\[([^\]]*)\]\(([^)\s]+)\)/.exec(bild) ?? [];
      const pfadBild = aufloesen(pfad, ziel);
      if (pfadBild.startsWith("docs/") && pfadBild.endsWith(".svg")) {
        teile.push(<img key={index} src={`/api/v1/quality/documents/file?path=${encodeURIComponent(pfadBild)}`} alt={alt} className="dokument-bild" loading="lazy" />);
      } else teile.push(alt);
    } else if (verweis) {
      const [, beschriftung = "", ziel = ""] = /\[([^\]]+)\]\(([^)\s]+)\)/.exec(verweis) ?? [];
      const aufgeloest = aufloesen(pfad, ziel.split("#")[0] ?? "");
      if (/^https?:\/\//.test(ziel)) {
        teile.push(
          <a key={index} href={ziel} target="_blank" rel="noreferrer noopener">
            <Inline text={beschriftung} pfad={pfad} />
          </a>,
        );
      } else if (aufgeloest.startsWith("docs/") && aufgeloest.endsWith(".md")) {
        teile.push(
          <Link key={index} to={`/qualitaet/dokument?pfad=${encodeURIComponent(aufgeloest)}`}>
            <Inline text={beschriftung} pfad={pfad} />
          </Link>,
        );
      } else {
        teile.push(
          <span key={index} className="dokument-verweis-intern" title={aufgeloest}>
            <Inline text={beschriftung} pfad={pfad} />
          </span>,
        );
      }
    } else if (fett) teile.push(<strong key={index}>{fett.slice(2, -2)}</strong>);
    else teile.push(<em key={index}>{ganz.slice(1, -1)}</em>);
    stelle = index + ganz.length;
  }
  if (stelle < text.length) teile.push(text.slice(stelle));
  return <>{teile}</>;
}

export function Markdown({ text, pfad, ohneTitel = false }: { text: string; pfad: string; ohneTitel?: boolean }) {
  const bloecke = zerlegeMarkdown(text);
  const sichtbar = ohneTitel && bloecke[0]?.art === "ueberschrift" && bloecke[0].ebene === 1 ? bloecke.slice(1) : bloecke;
  return (
    <div className="dokument">
      {sichtbar.map((b, i) => {
        switch (b.art) {
          case "ueberschrift": {
            const Tag = `h${Math.min(b.ebene + 1, 6)}` as "h2";
            return (
              <Tag key={i}>
                <Inline text={b.text} pfad={pfad} />
              </Tag>
            );
          }
          case "absatz":
            return (
              <p key={i}>
                <Inline text={b.text} pfad={pfad} />
              </p>
            );
          case "liste": {
            const Tag = b.geordnet ? "ol" : "ul";
            return (
              <Tag key={i}>
                {b.punkte.map((p, j) => (
                  <li key={j}>
                    <Inline text={p} pfad={pfad} />
                  </li>
                ))}
              </Tag>
            );
          }
          case "tabelle":
            return (
              <div key={i} className="tabelle-rahmen dokument-tabelle">
                <table className="tabelle">
                  <thead>
                    <tr>
                      {b.kopf.map((k, j) => (
                        <th key={j} scope="col" data-zahl={b.rechts[j] ? "" : undefined}>
                          <Inline text={k} pfad={pfad} />
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {b.zeilen.map((z, j) => (
                      <tr key={j}>
                        {z.map((zelle, k) => (
                          <td key={k} data-zahl={b.rechts[k] ? "" : undefined}>
                            <Inline text={zelle} pfad={pfad} />
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            );
          case "code":
            return (
              <pre key={i} className="dokument-code">
                <code>{b.text}</code>
              </pre>
            );
          case "zitat":
            return (
              <blockquote key={i}>
                <Inline text={b.text} pfad={pfad} />
              </blockquote>
            );
          case "linie":
            return <hr key={i} />;
          default:
            return <Fragment key={i} />;
        }
      })}
    </div>
  );
}
