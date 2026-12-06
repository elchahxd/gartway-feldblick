import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, UserPlus } from "lucide-react";
import { useState } from "react";
import { api } from "../api/client";
import { useSitzung } from "../api/sitzung";
import { Abzeichen, Auswahl, Knopf, Kontrollkasten, Meldung, Textfeld } from "../components/Grundbausteine";
import { Dialog, Tabelle } from "../components/Struktur";
import { FehlerZustand, fehlerText, Skelett } from "../components/Zustaende";
import { useSprache, type Schluessel } from "../i18n";
import { EigenerSchluessel } from "../entwickler/Schluesseldialog";
import type { Konto, Schluesselzeile } from "./typen";

const ROLLEN = ["CONTRIBUTOR", "REVIEWER", "MANAGER", "ADMIN"] as const;
type Rolle = (typeof ROLLEN)[number];

function Kontodialog({ konto, offen, schliessen }: { konto: Konto | null; offen: boolean; schliessen: () => void }) {
  const { t, sprache } = useSprache();
  const client = useQueryClient();
  const neu = konto === null;
  const [email, setzeEmail] = useState("");
  const [name, setzeName] = useState(konto?.display_name ?? "");
  const [rolle, setzeRolle] = useState<Rolle>(konto?.role ?? "CONTRIBUTOR");
  const [kontoSprache, setzeKontoSprache] = useState<"de" | "en">(konto?.language ?? "de");
  const [aktiv, setzeAktiv] = useState(konto?.active ?? true);
  const [passwort, setzePasswort] = useState("");
  const speichern = useMutation({
    mutationFn: () =>
      neu
        ? api<Konto>("/api/v1/admin/accounts", { methode: "POST", body: { email, display_name: name, role: rolle, password: passwort, language: kontoSprache } })
        : api<Konto>(`/api/v1/admin/accounts/${konto.id}`, {
            methode: "PATCH",
            body: { display_name: name, role: rolle, language: kontoSprache, active: aktiv, ...(passwort ? { password: passwort } : {}) },
          }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["betrieb", "konten"] });
      schliessen();
    },
  });
  const passwortFehler = passwort && passwort.length < 12 ? t("betrieb.passwortKurz") : undefined;
  const bereit = name.trim() && (!neu || (email.includes("@") && passwort.length >= 12)) && !passwortFehler;
  return (
    <Dialog
      offen={offen}
      schliessen={schliessen}
      titel={neu ? t("betrieb.kontoAnlegen") : t("betrieb.kontoBearbeiten", { name: konto.display_name })}
      fuss={
        <>
          <Knopf art="leise" onClick={schliessen}>
            {t("betrieb.abbrechenDialog")}
          </Knopf>
          <Knopf art="haupt" disabled={!bereit} laedt={speichern.isPending} onClick={() => speichern.mutate()}>
            {neu ? t("betrieb.anlegen") : t("betrieb.speichern")}
          </Knopf>
        </>
      }
    >
      <form
        className="formular-raster formular-schmal"
        onSubmit={(e) => {
          e.preventDefault();
          if (bereit) speichern.mutate();
        }}
      >
        {neu && <Textfeld beschriftung={t("betrieb.email")} type="email" autoComplete="off" value={email} onChange={(e) => setzeEmail(e.target.value)} />}
        <Textfeld beschriftung={t("betrieb.anzeigename")} value={name} onChange={(e) => setzeName(e.target.value)} />
        <Auswahl beschriftung={t("betrieb.rolle")} hilfe={t("betrieb.rolleHilfe")} value={rolle} onChange={(e) => setzeRolle(e.target.value as Rolle)} optionen={ROLLEN.map((r) => ({ wert: r, text: t(`rolle.${r}`) }))} />
        <Auswahl
          beschriftung={t("betrieb.kontosprache")}
          value={kontoSprache}
          onChange={(e) => setzeKontoSprache(e.target.value as "de" | "en")}
          optionen={[
            { wert: "de", text: t("sprache.de") },
            { wert: "en", text: t("sprache.en") },
          ]}
        />
        <Textfeld
          beschriftung={neu ? t("betrieb.startpasswort") : t("betrieb.neuesPasswort")}
          hilfe={neu ? t("betrieb.startpasswortHilfe") : t("betrieb.neuesPasswortHilfe")}
          type="password"
          autoComplete="new-password"
          value={passwort}
          fehler={passwortFehler}
          onChange={(e) => setzePasswort(e.target.value)}
        />
        {!neu && <Kontrollkasten beschriftung={t("betrieb.kontoAktiv")} hilfe={t("betrieb.kontoAktivHilfe")} checked={aktiv} onChange={(e) => setzeAktiv(e.target.checked)} />}
        {speichern.isError && <Meldung art="fehler">{fehlerText(speichern.error, sprache, t("betrieb.speichernFehler"))}</Meldung>}
      </form>
    </Dialog>
  );
}

export function KontenBereich() {
  const { t, sprache, datumZeit, zahl } = useSprache();
  const { konto: ich } = useSitzung();
  const client = useQueryClient();
  const [dialog, setzeDialog] = useState<{ konto: Konto | null } | null>(null);
  const [schluesselDialog, setzeSchluesselDialog] = useState(false);
  const konten = useQuery({ queryKey: ["betrieb", "konten"], queryFn: () => api<Konto[]>("/api/v1/admin/accounts") });
  const schluessel = useQuery({ queryKey: ["betrieb", "schluessel"], queryFn: () => api<Schluesselzeile[]>("/api/v1/admin/api-keys") });
  const widerrufen = useMutation({
    mutationFn: (id: string) => api<null>(`/api/v1/admin/api-keys/${id}`, { methode: "DELETE" }),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["betrieb", "schluessel"] }),
  });
  return (
    <div className="betrieb-inhalt">
      <section className="tafel abschnitt" aria-labelledby="titel-konten">
        <div className="abschnitt-kopf">
          <h2 id="titel-konten">{t("betrieb.konten")}</h2>
          <Knopf art="haupt" symbol={<UserPlus aria-hidden="true" />} onClick={() => setzeDialog({ konto: null })}>
            {t("betrieb.kontoAnlegen")}
          </Knopf>
        </div>
        {konten.isPending ? (
          <Skelett zeilen={4} hoehe={20} />
        ) : konten.isError ? (
          <FehlerZustand fehler={konten.error} erneut={() => void konten.refetch()} />
        ) : (
          <Tabelle
            spalten={[
              {
                id: "name",
                titel: t("betrieb.person"),
                wert: (k: Konto) => k.display_name,
                anzeige: (k: Konto) => (
                  <span className="taxon-zelle">
                    <span>{k.display_name}</span>
                    <span className="ergebnis-fein">{k.email}</span>
                  </span>
                ),
              },
              { id: "rolle", titel: t("betrieb.rolle"), wert: (k: Konto) => k.role ?? "", anzeige: (k: Konto) => (k.role ? t(`rolle.${k.role}`) : t("allgemein.keine")) },
              { id: "zustand", titel: t("betrieb.status"), wert: (k: Konto) => (k.active ? 1 : 0), anzeige: (k: Konto) => <Abzeichen art={k.active ? "erfolg" : "neutral"}>{k.active ? t("betrieb.aktiv") : t("betrieb.gesperrt")}</Abzeichen> },
              { id: "anmeldung", titel: t("betrieb.letzteAnmeldung"), wert: (k: Konto) => k.last_login_at ?? "", anzeige: (k: Konto) => (k.last_login_at ? datumZeit(k.last_login_at) : t("betrieb.nie")) },
              { id: "sitzungen", titel: t("betrieb.sitzungen"), wert: (k: Konto) => k.sessions, zahl: true },
              { id: "schluessel", titel: t("betrieb.schluessel"), wert: (k: Konto) => k.api_keys, zahl: true },
              {
                id: "aktion",
                titel: t("betrieb.aktion"),
                wert: () => null,
                sortierbar: false,
                anzeige: (k: Konto) => (
                  <Knopf groesse="klein" art="leise" onClick={() => setzeDialog({ konto: k })}>
                    {t("betrieb.bearbeiten")}
                    <span className="nur-vorleser"> {k.display_name}</span>
                  </Knopf>
                ),
              },
            ]}
            zeilen={konten.data}
            schluessel={(k) => k.id}
            beschriftung={t("betrieb.konten")}
          />
        )}
        {ich && <p className="ergebnis-fein">{t("betrieb.eigenesKonto")}</p>}
      </section>

      <section className="tafel abschnitt" aria-labelledby="titel-schluessel">
        <div className="abschnitt-kopf">
          <h2 id="titel-schluessel">{t("betrieb.alleSchluessel")}</h2>
          <Knopf symbol={<KeyRound aria-hidden="true" />} onClick={() => setzeSchluesselDialog(true)}>
            {t("betrieb.schluesselAnlegen")}
          </Knopf>
        </div>
        <p className="abschnitt-text">{t("betrieb.alleSchluesselText")}</p>
        {widerrufen.isError && <Meldung art="fehler">{fehlerText(widerrufen.error, sprache, t("betrieb.aktionFehler"))}</Meldung>}
        {schluessel.isPending ? (
          <Skelett zeilen={3} hoehe={20} />
        ) : schluessel.isError ? (
          <FehlerZustand fehler={schluessel.error} erneut={() => void schluessel.refetch()} />
        ) : schluessel.data.length ? (
          <Tabelle
            spalten={[
              { id: "name", titel: t("betrieb.schluesselName"), wert: (s: Schluesselzeile) => s.name, anzeige: (s: Schluesselzeile) => (
                <span className="taxon-zelle">
                  <span>{s.name}</span>
                  <code className="ergebnis-fein">{s.prefix}…</code>
                </span>
              ) },
              { id: "inhaber", titel: t("betrieb.inhaber"), wert: (s: Schluesselzeile) => s.account_email },
              { id: "rechte", titel: t("betrieb.schluesselRechte"), wert: (s: Schluesselzeile) => s.scopes.join(","), anzeige: (s: Schluesselzeile) => s.scopes.map((r) => t(`betrieb.recht_${r}` as Schluessel)).join(", ") },
              { id: "grenze", titel: t("betrieb.grenze"), wert: (s: Schluesselzeile) => s.per_minute, anzeige: (s: Schluesselzeile) => t("betrieb.jeMinute", { anzahl: zahl(s.per_minute) }), zahl: true },
              { id: "genutzt", titel: t("betrieb.zuletztGenutzt"), wert: (s: Schluesselzeile) => s.last_used_at ?? "", anzeige: (s: Schluesselzeile) => (s.last_used_at ? datumZeit(s.last_used_at) : t("betrieb.nie")) },
              {
                id: "zustand",
                titel: t("betrieb.status"),
                wert: (s: Schluesselzeile) => (s.revoked_at ? 0 : 1),
                anzeige: (s: Schluesselzeile) =>
                  s.revoked_at ? (
                    <Abzeichen art="neutral">{t("betrieb.widerrufen")}</Abzeichen>
                  ) : s.expires_at && Date.parse(s.expires_at) < Date.now() ? (
                    <Abzeichen art="warnung">{t("betrieb.abgelaufen")}</Abzeichen>
                  ) : (
                    <Abzeichen art="erfolg">{t("betrieb.gueltigBis", { datum: s.expires_at ? datumZeit(s.expires_at) : t("betrieb.unbefristet") })}</Abzeichen>
                  ),
              },
              {
                id: "aktion",
                titel: t("betrieb.aktion"),
                wert: () => null,
                sortierbar: false,
                anzeige: (s: Schluesselzeile) =>
                  s.revoked_at ? null : (
                    <Knopf groesse="klein" art="gefahr" laedt={widerrufen.isPending && widerrufen.variables === s.id} onClick={() => widerrufen.mutate(s.id)}>
                      {t("betrieb.widerrufenAktion")}
                      <span className="nur-vorleser"> {s.name}</span>
                    </Knopf>
                  ),
              },
            ]}
            zeilen={schluessel.data}
            schluessel={(s) => s.id}
            beschriftung={t("betrieb.alleSchluessel")}
          />
        ) : (
          <p className="leiste-hinweis">{t("betrieb.keineSchluessel")}</p>
        )}
      </section>
      {dialog && <Kontodialog key={dialog.konto?.id ?? "neu"} konto={dialog.konto} offen schliessen={() => setzeDialog(null)} />}
      <EigenerSchluessel offen={schluesselDialog} schliessen={() => setzeSchluesselDialog(false)} />
    </div>
  );
}
