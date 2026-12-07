import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing, ChevronDown, ChevronUp, Plus, Send, Trash2, Webhook as WebhookSymbol } from "lucide-react";
import { useState } from "react";
import { api, ApiFehler } from "../api/client";
import { Abzeichen, Auswahl, Knopf, Kontrollkasten, Meldung, Textfeld } from "../components/Grundbausteine";
import { Dialog, Tabelle } from "../components/Struktur";
import { FehlerZustand, fehlerText, LeerZustand, Skelett } from "../components/Zustaende";
import { useSprache, type Schluessel } from "../i18n";
import type { Projekt } from "../pages/Projekte";
import { Codeblock } from "./Codeblock";
import { SIGNATUR_PRUEFEN } from "./beispiele";

const EREIGNISSE = ["job.succeeded", "job.failed", "job.cancelled"] as const;
type Ereignis = (typeof EREIGNISSE)[number];

interface Webhook {
  id: string;
  project_id: string;
  url: string;
  events: Ereignis[];
  active: boolean;
  created_at: string;
}

export interface Zustellung {
  id: string;
  event: string;
  attempts: number;
  status_code: number | null;
  error: string | null;
  duration_ms: number | null;
  delivered_at: string | null;
  created_at: string;
}

/* Solange der Dienst Webhooks abgeschaltet ist, wartet eine Zustellung bis zu sieben Tage und
 * wird danach verworfen. Beides ist kein Fehler des Empfängers. */
const WARTET = "dienst_abgeschaltet";
const VERWORFEN = "verworfen_dienst_abgeschaltet";

export type ZustellungsZustand = "zugestellt" | "wartet" | "verworfen" | "fehler";

export function zustellungsZustand(z: Pick<Zustellung, "delivered_at" | "error">): ZustellungsZustand {
  if (z.delivered_at) return "zugestellt";
  if (z.error === VERWORFEN) return "verworfen";
  if (z.error && z.error !== WARTET) return "fehler";
  return "wartet";
}

/* Text zum Grund einer offenen oder verworfenen Zustellung, sonst der gemeldete Code. */
export function zustellungsGrund(t: (s: Schluessel) => string, fehler: string | null): string {
  if (fehler === WARTET) return t("entwickler.grund_dienst_abgeschaltet");
  if (fehler === VERWORFEN) return t("entwickler.grund_verworfen_dienst_abgeschaltet");
  return fehler ?? "";
}

function ereignisText(t: (s: Schluessel) => string, ereignis: string): string {
  return t(`entwickler.ereignis_${ereignis}` as Schluessel);
}

function Anlegedialog({ projekt, offen, schliessen }: { projekt: string; offen: boolean; schliessen: () => void }) {
  const { t, sprache } = useSprache();
  const client = useQueryClient();
  const [adresse, setzeAdresse] = useState("https://");
  const [ereignisse, setzeEreignisse] = useState<Ereignis[]>([...EREIGNISSE]);
  const [geheim, setzeGeheim] = useState<string | null>(null);
  const anlegen = useMutation({
    mutationFn: () => api<Webhook & { secret: string }>(`/api/v1/projects/${projekt}/webhooks`, { methode: "POST", body: { url: adresse.trim(), events: ereignisse } }),
    onSuccess: (ergebnis) => {
      setzeGeheim(ergebnis.secret);
      void client.invalidateQueries({ queryKey: ["entwickler", "webhooks", projekt] });
    },
  });
  const zu = () => {
    setzeGeheim(null);
    setzeAdresse("https://");
    setzeEreignisse([...EREIGNISSE]);
    anlegen.reset();
    schliessen();
  };
  const adressFehler = anlegen.error instanceof ApiFehler && anlegen.error.felder.includes("url") ? t("entwickler.webhookAdresseFehler") : undefined;
  const bereit = /^https?:\/\/[^\s/]+/.test(adresse.trim()) && ereignisse.length > 0;
  return (
    <Dialog
      offen={offen}
      schliessen={zu}
      titel={t("entwickler.webhookAnlegen")}
      fuss={
        geheim ? (
          <Knopf art="haupt" onClick={zu}>
            {t("betrieb.fertigGesichert")}
          </Knopf>
        ) : (
          <>
            <Knopf art="leise" onClick={zu}>
              {t("betrieb.abbrechenDialog")}
            </Knopf>
            <Knopf art="haupt" disabled={!bereit} laedt={anlegen.isPending} onClick={() => anlegen.mutate()}>
              {t("betrieb.anlegen")}
            </Knopf>
          </>
        )
      }
    >
      {geheim ? (
        <div className="abschnitt">
          <Meldung art="warnung">{t("entwickler.webhookGeheimnis")}</Meldung>
          <pre className="befehl schluessel-geheim">
            <code>{geheim}</code>
          </pre>
        </div>
      ) : (
        <form
          className="formular-raster formular-schmal"
          onSubmit={(e) => {
            e.preventDefault();
            if (bereit) anlegen.mutate();
          }}
        >
          <Textfeld
            beschriftung={t("entwickler.webhookAdresse")}
            hilfe={t("entwickler.webhookAdresseHilfe")}
            fehler={adressFehler}
            type="url"
            inputMode="url"
            spellCheck={false}
            autoComplete="off"
            value={adresse}
            onChange={(e) => setzeAdresse(e.target.value)}
          />
          <fieldset className="auswahlgruppe">
            <legend>{t("entwickler.webhookEreignisse")}</legend>
            {EREIGNISSE.map((e) => (
              <Kontrollkasten
                key={e}
                beschriftung={ereignisText(t, e)}
                checked={ereignisse.includes(e)}
                onChange={() => setzeEreignisse((alt) => (alt.includes(e) ? alt.filter((x) => x !== e) : [...alt, e]))}
              />
            ))}
          </fieldset>
          {anlegen.isError && !adressFehler && <Meldung art="fehler">{fehlerText(anlegen.error, sprache, t("entwickler.aktionFehler"))}</Meldung>}
        </form>
      )}
    </Dialog>
  );
}

function Zustellungen({ webhook }: { webhook: Webhook }) {
  const { t, datumZeit, zahl } = useSprache();
  const abfrage = useQuery({
    queryKey: ["entwickler", "zustellungen", webhook.id],
    queryFn: () => api<Zustellung[]>(`/api/v1/webhooks/${webhook.id}/deliveries?limit=20`),
    refetchInterval: (q) =>
      (q.state.data ?? []).some((z) => !z.delivered_at && z.attempts < 5 && z.error !== WARTET && z.error !== VERWORFEN) ? 3000 : false,
  });
  if (abfrage.isPending) return <Skelett zeilen={2} hoehe={20} />;
  if (abfrage.isError) return <FehlerZustand fehler={abfrage.error} erneut={() => void abfrage.refetch()} />;
  if (!abfrage.data.length) return <p className="leise-text">{t("entwickler.zustellungenLeer")}</p>;
  return (
    <Tabelle
      beschriftung={t("entwickler.zustellungen")}
      zeilen={abfrage.data}
      schluessel={(z) => z.id}
      spalten={[
        { id: "zeit", titel: t("entwickler.spalte_zeit"), wert: (z) => z.created_at, anzeige: (z) => datumZeit(z.created_at) },
        { id: "ereignis", titel: t("entwickler.spalte_ereignis"), wert: (z) => z.event, anzeige: (z) => ereignisText(t, z.event) },
        {
          id: "zustand",
          titel: t("entwickler.spalte_zustand"),
          wert: (z) => ({ zugestellt: 3, wartet: 2, verworfen: 1, fehler: 0 })[zustellungsZustand(z)],
          anzeige: (z) => {
            const zustand = zustellungsZustand(z);
            if (zustand === "zugestellt") return <Abzeichen art="erfolg">{t("entwickler.zustellung_zugestellt")}</Abzeichen>;
            if (zustand === "fehler") return <Abzeichen art="fehler">{t("entwickler.zustellung_fehler")}</Abzeichen>;
            if (zustand === "verworfen") return <Abzeichen art="warnung">{t("entwickler.zustellung_verworfen")}</Abzeichen>;
            return <Abzeichen art="neutral">{t("entwickler.zustellung_offen")}</Abzeichen>;
          },
        },
        { id: "status", titel: t("entwickler.spalte_status"), wert: (z) => z.status_code, anzeige: (z) => (z.status_code ? <code>{z.status_code}</code> : zustellungsGrund(t, z.error)), zahl: true },
        { id: "versuche", titel: t("entwickler.spalte_versuche"), wert: (z) => z.attempts, zahl: true },
        { id: "dauer", titel: t("entwickler.spalte_dauer"), wert: (z) => z.duration_ms, anzeige: (z) => (z.duration_ms === null ? "" : t("entwickler.millisekunden", { anzahl: zahl(z.duration_ms) })), zahl: true },
      ]}
    />
  );
}

function WebhookKarte({ webhook, entfernen }: { webhook: Webhook; entfernen: (w: Webhook) => void }) {
  const { t, sprache, datum } = useSprache();
  const client = useQueryClient();
  const [offen, setzeOffen] = useState(false);
  const testen = useMutation({
    mutationFn: () => api<Zustellung>(`/api/v1/webhooks/${webhook.id}/ping`, { methode: "POST" }),
    onSuccess: () => {
      setzeOffen(true);
      void client.invalidateQueries({ queryKey: ["entwickler", "zustellungen", webhook.id] });
    },
  });
  return (
    <li className="webhook-karte">
      <div className="webhook-kopf">
        <WebhookSymbol aria-hidden="true" className="webhook-symbol" />
        <div className="webhook-ziel">
          <code className="webhook-adresse">{webhook.url}</code>
          <div className="webhook-ereignisse">
            {webhook.events.map((e) => (
              <Abzeichen key={e} art="hinweis">
                {ereignisText(t, e)}
              </Abzeichen>
            ))}
            <span className="leise-text">{t("entwickler.webhookAngelegt", { datum: datum(webhook.created_at) })}</span>
          </div>
        </div>
        <div className="webhook-aktionen">
          <Knopf art="zweit" groesse="klein" symbol={<Send aria-hidden="true" />} laedt={testen.isPending} onClick={() => testen.mutate()}>
            {t("entwickler.webhookTesten")}
          </Knopf>
          <Knopf
            art="leise"
            groesse="klein"
            symbol={offen ? <ChevronUp aria-hidden="true" /> : <ChevronDown aria-hidden="true" />}
            aria-expanded={offen}
            aria-controls={`zustellungen-${webhook.id}`}
            onClick={() => setzeOffen((o) => !o)}
          >
            {offen ? t("entwickler.zustellungenVerbergen") : t("entwickler.zustellungenZeigen")}
          </Knopf>
          <Knopf art="leise" groesse="klein" nurSymbol symbol={<Trash2 aria-hidden="true" />} onClick={() => entfernen(webhook)}>
            {t("entwickler.webhookEntfernen")}
          </Knopf>
        </div>
      </div>
      {testen.isSuccess && <Meldung art="erfolg">{t("entwickler.webhookGetestet")}</Meldung>}
      {testen.isError && <Meldung art="fehler">{fehlerText(testen.error, sprache, t("entwickler.aktionFehler"))}</Meldung>}
      {offen && (
        <div className="webhook-zustellungen" id={`zustellungen-${webhook.id}`}>
          <Zustellungen webhook={webhook} />
        </div>
      )}
    </li>
  );
}

export function WebhooksBereich() {
  const { t, sprache } = useSprache();
  const client = useQueryClient();
  const projekte = useQuery({ queryKey: ["projekte"], queryFn: () => api<Projekt[]>("/api/v1/projects") });
  const [gewaehlt, setzeGewaehlt] = useState<string | null>(null);
  const [dialog, setzeDialog] = useState(false);
  const [loeschen, setzeLoeschen] = useState<Webhook | null>(null);
  const projekt = gewaehlt ?? projekte.data?.[0]?.id ?? null;
  const hooks = useQuery({
    queryKey: ["entwickler", "webhooks", projekt],
    queryFn: () => api<Webhook[]>(`/api/v1/projects/${projekt}/webhooks`),
    enabled: projekt !== null,
  });
  const entfernen = useMutation({
    mutationFn: (w: Webhook) => api<null>(`/api/v1/webhooks/${w.id}`, { methode: "DELETE" }),
    onSuccess: () => {
      setzeLoeschen(null);
      void client.invalidateQueries({ queryKey: ["entwickler", "webhooks", projekt] });
    },
  });

  let inhalt: React.JSX.Element;
  if (projekte.isPending || (projekt && hooks.isPending)) inhalt = <Skelett zeilen={3} hoehe={24} />;
  else if (projekte.isError) inhalt = <FehlerZustand fehler={projekte.error} erneut={() => void projekte.refetch()} />;
  else if (!projekt) inhalt = <LeerZustand titel={t("entwickler.keinProjekt")} text={t("entwickler.keinProjektText")} />;
  else if (hooks.isError) inhalt = <FehlerZustand fehler={hooks.error} erneut={() => void hooks.refetch()} />;
  else if (!hooks.data?.length)
    inhalt = (
      <LeerZustand
        symbol={<BellRing aria-hidden="true" />}
        titel={t("entwickler.webhookLeer")}
        text={t("entwickler.webhookLeerText")}
        aktion={
          <Knopf art="haupt" symbol={<Plus aria-hidden="true" />} onClick={() => setzeDialog(true)}>
            {t("entwickler.webhookAnlegen")}
          </Knopf>
        }
      />
    );
  else
    inhalt = (
      <ul className="webhook-liste">
        {hooks.data.map((w) => (
          <WebhookKarte key={w.id} webhook={w} entfernen={setzeLoeschen} />
        ))}
      </ul>
    );

  return (
    <section className="abschnitt entwickler-webhooks" aria-labelledby="entwickler-webhooks">
      <div className="abschnitt-kopf">
        <div>
          <h2 id="entwickler-webhooks">{t("entwickler.webhooks")}</h2>
          <p className="abschnitt-text">{t("entwickler.webhooksText")}</p>
        </div>
      </div>
      <div className="webhook-raster">
        <div className="tafel webhook-tafel">
          {projekte.data && projekte.data.length > 0 && (
            <div className="webhook-werkzeug">
              <Auswahl
                beschriftung={t("entwickler.webhookProjekt")}
                value={projekt ?? ""}
                onChange={(e) => setzeGewaehlt(e.target.value)}
                optionen={projekte.data.map((p) => ({ wert: p.id, text: p.name }))}
              />
              {Boolean(hooks.data?.length) && (
                <Knopf art="zweit" symbol={<Plus aria-hidden="true" />} onClick={() => setzeDialog(true)}>
                  {t("entwickler.webhookAnlegen")}
                </Knopf>
              )}
            </div>
          )}
          {inhalt}
        </div>
        <div className="webhook-signatur">
          <h3>{t("entwickler.signatur")}</h3>
          <p className="abschnitt-text">{t("entwickler.signaturText")}</p>
          <Codeblock code={SIGNATUR_PRUEFEN} beschriftung="Python" />
        </div>
      </div>
      {projekt && <Anlegedialog projekt={projekt} offen={dialog} schliessen={() => setzeDialog(false)} />}
      <Dialog
        offen={loeschen !== null}
        schliessen={() => setzeLoeschen(null)}
        titel={t("entwickler.webhookEntfernenTitel")}
        fuss={
          <>
            <Knopf art="leise" onClick={() => setzeLoeschen(null)}>
              {t("betrieb.abbrechenDialog")}
            </Knopf>
            <Knopf art="gefahr" laedt={entfernen.isPending} onClick={() => loeschen && entfernen.mutate(loeschen)}>
              {t("entwickler.webhookEntfernen")}
            </Knopf>
          </>
        }
      >
        <p>{t("entwickler.webhookEntfernenText", { adresse: loeschen?.url ?? "" })}</p>
        {entfernen.isError && <Meldung art="fehler">{fehlerText(entfernen.error, sprache, t("entwickler.aktionFehler"))}</Meldung>}
      </Dialog>
    </section>
  );
}
