import { useInfiniteQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { useState } from "react";
import { api } from "../api/client";
import { Auswahl, Datumsfeld, Knopf, Textfeld } from "../components/Grundbausteine";
import { Tabelle } from "../components/Struktur";
import { FehlerZustand, LeerZustand, Skelett } from "../components/Zustaende";
import { uebersetzt } from "../foto/Ergebnisse";
import { useSprache } from "../i18n";
import type { Protokolleintrag, Protokollseite } from "./typen";

function kurz(wert: unknown): string {
  if (wert === null || wert === undefined) return "";
  if (typeof wert === "object") return JSON.stringify(wert);
  return String(wert);
}

/* Änderung als Liste „Feld: vorher → nachher“, ohne Werte, die das Protokoll schwärzt. */
function Aenderung({ eintrag }: { eintrag: Protokolleintrag }) {
  const schluessel = [...new Set([...Object.keys(eintrag.before ?? {}), ...Object.keys(eintrag.after ?? {})])];
  if (!schluessel.length) return null;
  return (
    <ul className="aenderungsliste">
      {schluessel.slice(0, 8).map((k) => {
        const vorher = eintrag.before?.[k];
        const nachher = eintrag.after?.[k];
        return (
          <li key={k}>
            <span className="aenderung-feld">{k}</span>{" "}
            {vorher !== undefined && <span className="aenderung-vorher">{kurz(vorher)}</span>}
            {vorher !== undefined && nachher !== undefined && <span aria-hidden="true"> → </span>}
            {nachher !== undefined && <span className="aenderung-nachher">{kurz(nachher)}</span>}
          </li>
        );
      })}
    </ul>
  );
}

/* Mitternacht nach einem Tag in Ortszeit, auch an Tagen mit 23 oder 25 Stunden. */
export function folgetag(tag: string): Date {
  const [jahr = 0, monat = 1, wert = 1] = tag.split("-").map(Number);
  return new Date(jahr, monat - 1, wert + 1);
}

export function ProtokollBereich() {
  const { t, datumZeit } = useSprache();
  const [aktion, setzeAktion] = useState("");
  const [objektart, setzeObjektart] = useState("");
  const [person, setzePerson] = useState("");
  const [von, setzeVon] = useState("");
  const [bis, setzeBis] = useState("");
  const filter = new URLSearchParams();
  if (aktion) filter.set("action", aktion);
  if (objektart) filter.set("object_type", objektart);
  if (person.trim()) filter.set("actor", person.trim());
  if (von) filter.set("since", new Date(`${von}T00:00:00`).toISOString());
  if (bis) filter.set("until", folgetag(bis).toISOString());
  const abfrage = useInfiniteQuery({
    queryKey: ["betrieb", "protokoll", filter.toString()],
    queryFn: ({ pageParam }) => {
      const seite = new URLSearchParams(filter);
      if (pageParam) seite.set("before", String(pageParam));
      return api<Protokollseite>(`/api/v1/admin/audit?${seite.toString()}`);
    },
    initialPageParam: 0,
    getNextPageParam: (letzte) => letzte.next_before ?? undefined,
  });
  const erste = abfrage.data?.pages[0];
  const eintraege = abfrage.data?.pages.flatMap((p) => p.events) ?? [];
  return (
    <div className="betrieb-inhalt">
      <section className="tafel abschnitt" aria-labelledby="titel-protokoll">
        <div className="abschnitt-kopf">
          <h2 id="titel-protokoll">{t("betrieb.protokoll")}</h2>
          <a className="knopf" data-art="zweit" href={`/api/v1/admin/audit.csv?${filter.toString()}`} download="protokoll.csv">
            <Download aria-hidden="true" />
            {t("betrieb.csv")}
          </a>
        </div>
        <form className="filterleiste" role="search" aria-label={t("betrieb.protokollFilter")} onSubmit={(e) => e.preventDefault()}>
          <Auswahl
            beschriftung={t("betrieb.aktion")}
            value={aktion}
            onChange={(e) => setzeAktion(e.target.value)}
            optionen={[{ wert: "", text: t("betrieb.alle") }, ...(erste?.actions ?? []).map((a) => ({ wert: a, text: uebersetzt(t, `auditaktion.${a}`, a) }))]}
          />
          <Auswahl
            beschriftung={t("betrieb.objektart")}
            value={objektart}
            onChange={(e) => setzeObjektart(e.target.value)}
            optionen={[{ wert: "", text: t("betrieb.alle") }, ...(erste?.object_types ?? []).map((o) => ({ wert: o, text: uebersetzt(t, `objektart.${o}`, o) }))]}
          />
          <Textfeld beschriftung={t("betrieb.person")} value={person} onChange={(e) => setzePerson(e.target.value)} />
          <Datumsfeld beschriftung={t("betrieb.von")} value={von} onChange={(e) => setzeVon(e.target.value)} />
          <Datumsfeld beschriftung={t("betrieb.bis")} value={bis} onChange={(e) => setzeBis(e.target.value)} />
        </form>
        {abfrage.isPending ? (
          <Skelett zeilen={8} hoehe={20} />
        ) : abfrage.isError ? (
          <FehlerZustand fehler={abfrage.error} erneut={() => void abfrage.refetch()} />
        ) : eintraege.length ? (
          <>
            <Tabelle
              spalten={[
                { id: "zeit", titel: t("betrieb.zeit"), wert: (e: Protokolleintrag) => e.at, anzeige: (e: Protokolleintrag) => datumZeit(e.at) },
                {
                  id: "person",
                  titel: t("betrieb.person"),
                  wert: (e: Protokolleintrag) => e.actor,
                  anzeige: (e: Protokolleintrag) => (e.actor === "System" ? t("betrieb.system") : e.actor_name ? `${e.actor_name} (${e.actor})` : e.actor),
                },
                { id: "aktion", titel: t("betrieb.aktion"), wert: (e: Protokolleintrag) => e.action, anzeige: (e: Protokolleintrag) => uebersetzt(t, `auditaktion.${e.action}`, e.action) },
                {
                  id: "objekt",
                  titel: t("betrieb.objekt"),
                  wert: (e: Protokolleintrag) => e.object_type,
                  anzeige: (e: Protokolleintrag) => (
                    <span className="taxon-zelle">
                      <span>{uebersetzt(t, `objektart.${e.object_type}`, e.object_type)}</span>
                      {e.object_id && <code className="ergebnis-fein">{e.object_id.slice(0, 13)}</code>}
                    </span>
                  ),
                },
                { id: "aenderung", titel: t("betrieb.aenderung"), wert: () => null, sortierbar: false, anzeige: (e: Protokolleintrag) => <Aenderung eintrag={e} /> },
              ]}
              zeilen={eintraege}
              schluessel={(e) => String(e.id)}
              beschriftung={t("betrieb.protokoll")}
            />
            {abfrage.hasNextPage && (
              <div>
                <Knopf art="zweit" laedt={abfrage.isFetchingNextPage} onClick={() => void abfrage.fetchNextPage()}>
                  {t("betrieb.weitereLaden")}
                </Knopf>
              </div>
            )}
          </>
        ) : (
          <LeerZustand titel={t("betrieb.protokollLeer")} text={t("betrieb.protokollLeerText")} />
        )}
      </section>
    </div>
  );
}
