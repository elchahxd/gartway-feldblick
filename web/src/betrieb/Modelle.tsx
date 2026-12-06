import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api/client";
import { Abzeichen, Knopf, Kontrollkasten, Meldung, Textbereich, Textfeld } from "../components/Grundbausteine";
import { Dialog, Tabelle } from "../components/Struktur";
import { FehlerZustand, fehlerText, Skelett } from "../components/Zustaende";
import { uebersetzt } from "../foto/Ergebnisse";
import { useSprache } from "../i18n";
import { bytesText, type GesperrtesModell, type Instanzeinstellungen, type Modelluebersicht, type Nachtest, type Registereintrag, type Schwellen } from "./typen";

export function NachtestHinweis({ nachtest }: { nachtest: Nachtest }) {
  const { t } = useSprache();
  return (
    <Meldung art="hinweis" titel={t("betrieb.nachtest")}>
      <p>{t("betrieb.nachtestText", { pruefsatz: nachtest.dataset, ablauf: nachtest.workflow })}</p>
      <pre className="befehl">
        <code>{nachtest.command}</code>
      </pre>
    </Meldung>
  );
}

function Fassungswechsel({ eintrag, schliessen }: { eintrag: Registereintrag | null; schliessen: (nachtest?: Nachtest | null) => void }) {
  const { t, sprache } = useSprache();
  const client = useQueryClient();
  const [grund, setzeGrund] = useState("");
  const wechseln = useMutation({
    mutationFn: () => api<{ entry: Registereintrag; retest: Nachtest | null }>(`/api/v1/operations/models/${eintrag?.id ?? ""}/activate`, { methode: "POST", body: { reason: grund } }),
    onSuccess: (ergebnis) => {
      void client.invalidateQueries({ queryKey: ["betrieb", "modelle"] });
      setzeGrund("");
      schliessen(ergebnis.retest);
    },
  });
  return (
    <Dialog
      offen={Boolean(eintrag)}
      schliessen={() => schliessen()}
      titel={t("betrieb.fassungAktivieren")}
      fuss={
        <>
          <Knopf art="leise" onClick={() => schliessen()}>
            {t("betrieb.abbrechenDialog")}
          </Knopf>
          <Knopf art="haupt" disabled={grund.trim().length < 3} laedt={wechseln.isPending} onClick={() => wechseln.mutate()}>
            {t("betrieb.aktivieren")}
          </Knopf>
        </>
      }
    >
      {eintrag && (
        <div className="abschnitt">
          <p>{t("betrieb.fassungAktivierenText", { modell: eintrag.name, fassung: eintrag.config_version })}</p>
          <Textbereich beschriftung={t("betrieb.grund")} hilfe={t("betrieb.grundHilfe")} rows={3} value={grund} onChange={(e) => setzeGrund(e.target.value)} />
          {wechseln.isError && <Meldung art="fehler">{fehlerText(wechseln.error, sprache, t("betrieb.aktionFehler"))}</Meldung>}
        </div>
      )}
    </Dialog>
  );
}

function SchwellenFormular({ schwellen, nachtest }: { schwellen: Schwellen; nachtest: Nachtest | undefined }) {
  const { t, sprache } = useSprache();
  const client = useQueryClient();
  const [werte, setzeWerte] = useState(() => ({
    max_set_size: String(schwellen.max_set_size),
    min_probability: String(schwellen.min_probability),
    rank_probability: String(schwellen.rank_probability),
    random_sample_rate: String(schwellen.random_sample_rate),
    conformal_level: String(schwellen.conformal_level),
  }));
  const [vierAugen, setzeVierAugen] = useState(schwellen.four_eyes);
  const [gespeichert, setzeGespeichert] = useState(false);
  const zahlen = Object.fromEntries(Object.entries(werte).map(([k, v]) => [k, Number(v.replace(",", "."))]));
  const speichern = useMutation({
    mutationFn: () => api<Instanzeinstellungen>("/api/v1/admin/settings", { methode: "PATCH", body: { review: { ...zahlen, four_eyes: vierAugen } } }),
    onSuccess: () => {
      setzeGespeichert(true);
      void client.invalidateQueries({ queryKey: ["betrieb", "modelle"] });
      void client.invalidateQueries({ queryKey: ["betrieb", "einstellungen"] });
    },
  });
  const feld = (name: keyof typeof werte, hilfe: string) => (
    <Textfeld
      beschriftung={t(`betrieb.schwelle_${name}`)}
      hilfe={hilfe}
      inputMode="decimal"
      value={werte[name]}
      fehler={speichern.error && "felder" in speichern.error && (speichern.error.felder as string[]).includes(`review.${name}`) ? t("betrieb.wertUngueltig") : undefined}
      onChange={(e) => {
        setzeGespeichert(false);
        setzeWerte((alt) => ({ ...alt, [name]: e.target.value }));
      }}
    />
  );
  return (
    <section className="tafel abschnitt" aria-labelledby="titel-schwellen">
      <h2 id="titel-schwellen">{t("betrieb.schwellen")}</h2>
      <p className="abschnitt-text">{t("betrieb.schwellenText")}</p>
      <form
        className="formular-raster"
        onSubmit={(e) => {
          e.preventDefault();
          speichern.mutate();
        }}
      >
        {feld("conformal_level", t("betrieb.schwelleHilfe_conformal_level"))}
        {feld("max_set_size", t("betrieb.schwelleHilfe_max_set_size"))}
        {feld("min_probability", t("betrieb.schwelleHilfe_min_probability"))}
        {feld("rank_probability", t("betrieb.schwelleHilfe_rank_probability"))}
        {feld("random_sample_rate", t("betrieb.schwelleHilfe_random_sample_rate"))}
        <Kontrollkasten beschriftung={t("betrieb.vierAugen")} hilfe={t("betrieb.vierAugenHilfe")} checked={vierAugen} onChange={(e) => {
          setzeGespeichert(false);
          setzeVierAugen(e.target.checked);
        }} />
        <div className="formular-fuss">
          <Knopf type="submit" art="haupt" laedt={speichern.isPending}>
            {t("betrieb.speichern")}
          </Knopf>
        </div>
      </form>
      {speichern.isError && <Meldung art="fehler">{fehlerText(speichern.error, sprache, t("betrieb.speichernFehler"))}</Meldung>}
      {gespeichert && (
        <>
          <Meldung art="erfolg">{t("betrieb.gespeichert")}</Meldung>
          {nachtest && <NachtestHinweis nachtest={nachtest} />}
        </>
      )}
    </section>
  );
}

export function ModelleBereich() {
  const { t, zahl, datumZeit } = useSprache();
  const [wechsel, setzeWechsel] = useState<Registereintrag | null>(null);
  const [nachtest, setzeNachtest] = useState<Nachtest | null>(null);
  const abfrage = useQuery({ queryKey: ["betrieb", "modelle"], queryFn: () => api<Modelluebersicht>("/api/v1/operations/models") });
  if (abfrage.isPending) return <Skelett zeilen={8} hoehe={24} />;
  if (abfrage.isError) return <FehlerZustand fehler={abfrage.error} erneut={() => void abfrage.refetch()} />;
  const daten = abfrage.data;
  const aufgaben = [...new Set(daten.registry.map((r) => r.task))];
  return (
    <div className="betrieb-inhalt">
      <section className="tafel abschnitt" aria-labelledby="titel-sperre">
        <h2 id="titel-sperre">{t("betrieb.modellsperre")}</h2>
        <p className="abschnitt-text">{t("betrieb.modellsperreText")}</p>
        {daten.models.length ? (
          <Tabelle
            spalten={[
              { id: "name", titel: t("betrieb.modell"), wert: (m: GesperrtesModell) => m.name, anzeige: (m: GesperrtesModell) => <code>{m.name}</code> },
              { id: "aufgabe", titel: t("betrieb.aufgabe"), wert: (m: GesperrtesModell) => m.task, anzeige: (m: GesperrtesModell) => uebersetzt(t, `betrieb.aufgabe_${m.task}`, m.task) },
              { id: "quelle", titel: t("betrieb.quelle"), wert: (m: GesperrtesModell) => m.source },
              { id: "revision", titel: t("betrieb.revision"), wert: (m: GesperrtesModell) => m.revision, anzeige: (m: GesperrtesModell) => <code title={m.revision}>{m.revision.slice(0, 10)}</code> },
              { id: "lizenz", titel: t("betrieb.lizenz"), wert: (m: GesperrtesModell) => m.license },
              {
                id: "zugang",
                titel: t("betrieb.zugang"),
                wert: (m: GesperrtesModell) => m.access,
                anzeige: (m: GesperrtesModell) => <Abzeichen art={m.access === "token" ? "warnung" : "neutral"}>{uebersetzt(t, `betrieb.zugang_${m.access}`, m.access)}</Abzeichen>,
              },
              {
                id: "einsatz",
                titel: t("betrieb.einsatz"),
                wert: (m: GesperrtesModell) => m.standard_use ?? "",
                anzeige: (m: GesperrtesModell) => (m.standard_use ? t(`betrieb.einsatz_${m.standard_use}`) : ""),
              },
              { id: "groesse", titel: t("betrieb.groesse"), wert: (m: GesperrtesModell) => m.bytes, anzeige: (m: GesperrtesModell) => bytesText(m.bytes, zahl), zahl: true },
            ]}
            zeilen={daten.models}
            schluessel={(m) => m.name}
            beschriftung={t("betrieb.modellsperre")}
          />
        ) : (
          <p className="leiste-hinweis">{t("betrieb.keineSperre")}</p>
        )}
      </section>

      <section className="tafel abschnitt" aria-labelledby="titel-register">
        <h2 id="titel-register">{t("betrieb.register")}</h2>
        <p className="abschnitt-text">{t("betrieb.registerText")}</p>
        {nachtest && <NachtestHinweis nachtest={nachtest} />}
        {aufgaben.length === 0 && <p className="leiste-hinweis">{t("betrieb.keinRegister")}</p>}
        {aufgaben.map((aufgabe) => (
          <div key={aufgabe} className="register-gruppe">
            <h3>{uebersetzt(t, `auftragsart.${aufgabe}`, aufgabe)}</h3>
            <ol className="fassungen">
              {daten.registry
                .filter((r) => r.task === aufgabe)
                .map((r) => (
                  <li key={r.id} className="fassung" data-aktiv={r.active || undefined}>
                    <div className="fassung-kopf">
                      <span className="fassung-name">
                        <code>{r.name}</code> {t("betrieb.fassung", { fassung: r.config_version })}
                      </span>
                      {r.active ? (
                        <Abzeichen art="erfolg">{t("betrieb.aktiv")}</Abzeichen>
                      ) : (
                        <Knopf groesse="klein" art="zweit" onClick={() => setzeWechsel(r)}>
                          {t("betrieb.aktivieren")}
                          <span className="nur-vorleser"> {t("betrieb.fassung", { fassung: r.config_version })}</span>
                        </Knopf>
                      )}
                    </div>
                    <dl className="fassung-werte">
                      {r.temperature !== null && (
                        <div>
                          <dt>{t("betrieb.temperatur")}</dt>
                          <dd>{zahl(r.temperature, 3)}</dd>
                        </div>
                      )}
                      {r.conformal_scores > 0 && (
                        <div>
                          <dt>{t("betrieb.konformitaet")}</dt>
                          <dd>{zahl(r.conformal_scores)}</dd>
                        </div>
                      )}
                      {r.prior_weight !== null && (
                        <div>
                          <dt>{t("betrieb.vorwissenGewicht")}</dt>
                          <dd>{zahl(r.prior_weight, 2)}</dd>
                        </div>
                      )}
                      {r.platt && (
                        <div>
                          <dt>{t("betrieb.platt")}</dt>
                          <dd>
                            a {zahl(r.platt.a ?? 0, 3)}, b {zahl(r.platt.b ?? 0, 3)}
                          </dd>
                        </div>
                      )}
                      <div>
                        <dt>{t("betrieb.angelegt")}</dt>
                        <dd>{datumZeit(r.created_at)}</dd>
                      </div>
                      {typeof r.dataset.pruefsatz === "string" && (
                        <div>
                          <dt>{t("betrieb.pruefsatz")}</dt>
                          <dd>{r.dataset.pruefsatz}</dd>
                        </div>
                      )}
                    </dl>
                    {r.reason && <p className="ergebnis-fein">{r.reason}</p>}
                  </li>
                ))}
            </ol>
          </div>
        ))}
      </section>

      <SchwellenFormular schwellen={daten.review} nachtest={daten.retest.find((n) => n.task === "species")} />
      <Fassungswechsel
        eintrag={wechsel}
        schliessen={(neu) => {
          setzeWechsel(null);
          if (neu) setzeNachtest(neu);
        }}
      />
    </div>
  );
}
