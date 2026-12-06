import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpen, FileJson, KeyRound, Plus } from "lucide-react";
import { useRef, useState, type KeyboardEvent } from "react";
import { api } from "../api/client";
import { Abzeichen, Chip, Knopf, Meldung } from "../components/Grundbausteine";
import { Tabelle } from "../components/Struktur";
import { FehlerZustand, fehlerText, LeerZustand, Skelett } from "../components/Zustaende";
import { Codeblock } from "../entwickler/Codeblock";
import { EigenerSchluessel } from "../entwickler/Schluesseldialog";
import { WebhooksBereich } from "../entwickler/Webhooks";
import { FEHLER_BEISPIEL, schritte, skriptAufruf, titelVon, type Codesprache, type Schritt } from "../entwickler/beispiele";
import { useSprache, type Schluessel } from "../i18n";
import { useBrotkrumen } from "../shell/Pfad";
import type { Projekt } from "./Projekte";

/* Namen von Kopfzeilen und Feldern der Schnittstelle stehen im Fließtext in Festbreitenschrift. */
const TECHNISCH =
  /\b(X-API-Key|X-Total-Count|Idempotency-Key|If-None-Match|Retry-After|ETag|Bearer|Link|limit|offset|code|message|fields|automatic|calibrated)\b/g;

function Technisch({ text }: { text: string }) {
  const teile = text.split(TECHNISCH);
  return (
    <>
      {teile.map((teil, i) => (i % 2 === 1 ? <code key={i}>{teil}</code> : teil))}
    </>
  );
}

interface EigenerSchluesselZeile {
  id: string;
  name: string;
  prefix: string;
  project_ids: string[];
  scopes: string[];
  per_minute: number;
  expires_at: string | null;
  revoked_at: string | null;
  last_used_at: string | null;
  created_at: string;
}

const SPRACHEN: { id: Codesprache; text: string }[] = [
  { id: "curl", text: "curl" },
  { id: "python", text: "Python" },
];

function Ablauf({ basis, projekt }: { basis: string; projekt: string }) {
  const { t } = useSprache();
  const liste = schritte(basis, projekt);
  const [aktiv, setzeAktiv] = useState<Schritt["id"]>("anmelden");
  const [sprache, setzeSprache] = useState<Codesprache>("curl");
  const knoepfe = useRef<Record<string, HTMLButtonElement | null>>({});
  const index = liste.findIndex((s) => s.id === aktiv);
  const schritt = liste[index] ?? liste[0];
  const taste = (ereignis: KeyboardEvent<HTMLOListElement>) => {
    let ziel = -1;
    if (ereignis.key === "ArrowDown") ziel = (index + 1) % liste.length;
    if (ereignis.key === "ArrowUp") ziel = (index - 1 + liste.length) % liste.length;
    if (ereignis.key === "Home") ziel = 0;
    if (ereignis.key === "End") ziel = liste.length - 1;
    const naechster = liste[ziel];
    if (!naechster) return;
    ereignis.preventDefault();
    setzeAktiv(naechster.id);
    knoepfe.current[naechster.id]?.focus();
  };
  if (!schritt) return null;
  return (
    <section className="abschnitt" aria-labelledby="entwickler-ablauf">
      <div className="abschnitt-kopf">
        <div>
          <h2 id="entwickler-ablauf">{t("entwickler.ablauf")}</h2>
          <p className="abschnitt-text">{t("entwickler.ablaufText")}</p>
        </div>
      </div>
      <div className="ablauf">
        <ol className="ablauf-schritte" role="tablist" aria-orientation="vertical" aria-label={t("entwickler.schritte")} onKeyDown={taste}>
          {liste.map((s, nummer) => {
            const gewaehlt = s.id === aktiv;
            return (
              <li key={s.id} role="presentation" data-erledigt={nummer < index || undefined}>
                <button
                  ref={(element) => {
                    knoepfe.current[s.id] = element;
                  }}
                  type="button"
                  role="tab"
                  id={`schritt-${s.id}`}
                  aria-selected={gewaehlt}
                  aria-controls="ablauf-code"
                  tabIndex={gewaehlt ? 0 : -1}
                  className="ablauf-schritt"
                  onClick={() => setzeAktiv(s.id)}
                >
                  <span className="ablauf-nummer" aria-hidden="true">
                    {nummer + 1}
                  </span>
                  <span className="ablauf-text">
                    <span className="ablauf-titel">{t(titelVon(s.id))}</span>
                    <span className="ablauf-erklaerung">
                      <Technisch text={t(`${titelVon(s.id)}Text` as Schluessel)} />
                    </span>
                  </span>
                </button>
              </li>
            );
          })}
        </ol>
        <div className="ablauf-code" id="ablauf-code" role="tabpanel" aria-labelledby={`schritt-${schritt.id}`}>
          <Codeblock
            code={schritt.code[sprache]}
            beschriftung={`${index + 1}. ${t(titelVon(schritt.id))}`}
            kopfzeile={
              <div className="codesprachen" role="group" aria-label={t("entwickler.codesprache")}>
                {SPRACHEN.map((s) => (
                  <Chip key={s.id} gedrueckt={sprache === s.id} onClick={() => setzeSprache(s.id)}>
                    {s.text}
                  </Chip>
                ))}
              </div>
            }
            fusszeile={t(`${titelVon(schritt.id)}Antwort` as Schluessel)}
          />
        </div>
      </div>
      <div className="ablauf-skript">
        <div>
          <h3>{t("entwickler.skript")}</h3>
          <p className="abschnitt-text">{t("entwickler.skriptText")}</p>
        </div>
        <Codeblock code={skriptAufruf(basis, projekt)} beschriftung="deploy/beispiele/api-beispiel.py" />
      </div>
    </section>
  );
}

function SchluesselBereich({ projekte, jetzt }: { projekte: Projekt[]; jetzt: number }) {
  const { t, sprache, datum, datumZeit, zahl } = useSprache();
  const client = useQueryClient();
  const [dialog, setzeDialog] = useState(false);
  const liste = useQuery({ queryKey: ["entwickler", "schluessel"], queryFn: () => api<EigenerSchluesselZeile[]>("/api/v1/api-keys") });
  const widerrufen = useMutation({
    mutationFn: (id: string) => api<null>(`/api/v1/api-keys/${id}`, { methode: "DELETE" }),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["entwickler", "schluessel"] }),
  });
  const namen = new Map(projekte.map((p) => [p.id, p.name]));
  const zustand = (z: EigenerSchluesselZeile): "aktiv" | "widerrufen" | "abgelaufen" => {
    if (z.revoked_at) return "widerrufen";
    if (z.expires_at && Date.parse(z.expires_at) < jetzt) return "abgelaufen";
    return "aktiv";
  };
  let inhalt: React.JSX.Element;
  if (liste.isPending) inhalt = <Skelett zeilen={3} hoehe={24} />;
  else if (liste.isError) inhalt = <FehlerZustand fehler={liste.error} erneut={() => void liste.refetch()} />;
  else if (!liste.data.length)
    inhalt = (
      <LeerZustand
        symbol={<KeyRound aria-hidden="true" />}
        titel={t("entwickler.schluesselLeer")}
        text={t("entwickler.schluesselLeerText")}
        aktion={
          <Knopf art="haupt" symbol={<Plus aria-hidden="true" />} onClick={() => setzeDialog(true)}>
            {t("entwickler.schluesselAnlegen")}
          </Knopf>
        }
      />
    );
  else
    inhalt = (
      <Tabelle
        beschriftung={t("entwickler.schluessel")}
        zeilen={liste.data}
        schluessel={(z) => z.id}
        start={{ spalte: "zustand", richtung: "ascending" }}
        spalten={[
          { id: "name", titel: t("entwickler.spalte_name"), wert: (z) => z.name, sortierbar: true },
          { id: "praefix", titel: t("entwickler.spalte_praefix"), wert: (z) => z.prefix, anzeige: (z) => <code>{z.prefix}…</code> },
          {
            id: "projekte",
            titel: t("entwickler.spalte_projekte"),
            wert: (z) => z.project_ids.map((p) => namen.get(p) ?? p.slice(0, 8)).join(", "),
          },
          {
            id: "rechte",
            titel: t("entwickler.spalte_rechte"),
            wert: (z) => z.scopes.join(","),
            anzeige: (z) => (
              <span className="abzeichen-reihe">
                {z.scopes.map((s) => (
                  <Abzeichen key={s}>{t(`betrieb.recht_${s}` as Schluessel)}</Abzeichen>
                ))}
              </span>
            ),
          },
          { id: "grenze", titel: t("entwickler.spalte_grenze"), wert: (z) => z.per_minute, anzeige: (z) => t("entwickler.proMinute", { anzahl: zahl(z.per_minute) }), zahl: true },
          { id: "ablauf", titel: t("entwickler.spalte_ablauf"), wert: (z) => z.expires_at, anzeige: (z) => (z.expires_at ? datum(z.expires_at) : t("entwickler.unbefristet")), sortierbar: true },
          { id: "genutzt", titel: t("entwickler.spalte_genutzt"), wert: (z) => z.last_used_at, anzeige: (z) => (z.last_used_at ? datumZeit(z.last_used_at) : t("entwickler.nieGenutzt")), sortierbar: true },
          {
            id: "zustand",
            titel: t("entwickler.spalte_zustand"),
            wert: (z) => ({ aktiv: 0, abgelaufen: 1, widerrufen: 2 })[zustand(z)],
            anzeige: (z) => {
              const stand = zustand(z);
              return <Abzeichen art={stand === "aktiv" ? "erfolg" : "neutral"}>{t(`entwickler.zustand_${stand}`)}</Abzeichen>;
            },
            sortierbar: true,
          },
          {
            id: "aktion",
            titel: t("entwickler.spalte_aktion"),
            wert: () => null,
            anzeige: (z) =>
              z.revoked_at ? null : (
                <Knopf art="leise" groesse="klein" laedt={widerrufen.isPending && widerrufen.variables === z.id} onClick={() => widerrufen.mutate(z.id)} aria-label={t("entwickler.widerrufenName", { name: z.name })}>
                  {t("entwickler.widerrufen")}
                </Knopf>
              ),
          },
        ]}
      />
    );
  return (
    <section className="abschnitt" aria-labelledby="entwickler-schluessel">
      <div className="abschnitt-kopf">
        <div>
          <h2 id="entwickler-schluessel">{t("entwickler.schluessel")}</h2>
          <p className="abschnitt-text">{t("entwickler.schluesselText")}</p>
        </div>
        {Boolean(liste.data?.length) && (
          <Knopf art="zweit" symbol={<Plus aria-hidden="true" />} onClick={() => setzeDialog(true)}>
            {t("entwickler.schluesselAnlegen")}
          </Knopf>
        )}
      </div>
      {widerrufen.isError && <Meldung art="fehler">{fehlerText(widerrufen.error, sprache, t("entwickler.aktionFehler"))}</Meldung>}
      <div className="tafel tafel-tabelle">{inhalt}</div>
      <EigenerSchluessel offen={dialog} schliessen={() => setzeDialog(false)} />
    </section>
  );
}

const REGELN: { id: string; beispiel: string }[] = [
  { id: "seiten", beispiel: 'X-Total-Count: 214\nLink: </api/v1/projects/…/photos?offset=100&limit=100>; rel="next"' },
  { id: "etag", beispiel: 'ETag: "6f1c…"\nIf-None-Match: "6f1c…"  →  304' },
  { id: "idempotenz", beispiel: "Idempotency-Key: wiese-nord-0001\nIdempotent-Replayed: true" },
  { id: "grenzen", beispiel: "429 Too Many Requests\nRetry-After: 12" },
  { id: "unsicherheit", beispiel: '"set_level": 0.9,\n"prediction_set": [ … ],\n"automatic": true' },
];

function Regeln() {
  const { t } = useSprache();
  return (
    <section className="abschnitt" aria-labelledby="entwickler-regeln">
      <h2 id="entwickler-regeln">{t("entwickler.regeln")}</h2>
      <dl className="regeln">
        {REGELN.map((r) => (
          <div key={r.id} className="regel">
            <dt>{t(`entwickler.regel_${r.id}` as Schluessel)}</dt>
            <dd>
              <p>
                <Technisch text={t(`entwickler.regel_${r.id}Text` as Schluessel)} />
              </p>
              <pre className="regel-beispiel">
                <code>{r.beispiel}</code>
              </pre>
            </dd>
          </div>
        ))}
        <div className="regel regel-breit">
          <dt>{t("entwickler.regel_fehler")}</dt>
          <dd>
            <p>
              <Technisch text={t("entwickler.regel_fehlerText")} />
            </p>
            <pre className="regel-beispiel">
              <code>{FEHLER_BEISPIEL}</code>
            </pre>
          </dd>
        </div>
      </dl>
    </section>
  );
}

export function Entwickler() {
  const { t } = useSprache();
  useBrotkrumen([]);
  const projekte = useQuery({ queryKey: ["projekte"], queryFn: () => api<Projekt[]>("/api/v1/projects") });
  const [jetzt] = useState(() => Date.now());
  const basis = window.location.origin;
  const projekt = projekte.data?.[0]?.id ?? "PROJEKT_ID";
  return (
    <div className="seite entwickler">
      <div className="seite-kopf">
        <div>
          <p className="seite-oberzeile">{t("entwickler.oberzeile")}</p>
          <h1>{t("entwickler.titel")}</h1>
          <p>{t("entwickler.einleitung")}</p>
        </div>
        <div className="seite-aktionen">
          <a className="knopf" data-art="haupt" href="/api/v1/docs">
            <BookOpen aria-hidden="true" />
            {t("entwickler.referenz")}
          </a>
          <a className="knopf" data-art="zweit" href="/api/v1/openapi.json" download="feldblick-openapi.json">
            <FileJson aria-hidden="true" />
            {t("entwickler.openapi")}
          </a>
        </div>
      </div>
      {projekte.isError && <FehlerZustand fehler={projekte.error} erneut={() => void projekte.refetch()} titel={t("entwickler.ladenFehler")} />}
      <Ablauf basis={basis} projekt={projekt} />
      <SchluesselBereich projekte={projekte.data ?? []} jetzt={jetzt} />
      <Regeln />
      <WebhooksBereich />
    </div>
  );
}
