import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, ExternalLink, Link2Off } from "lucide-react";
import { useState } from "react";
import { api } from "../api/client";
import { Abzeichen, Knopf, Meldung } from "../components/Grundbausteine";
import { useKopieren } from "../components/kopieren";
import { FehlerZustand, fehlerText, Skelett } from "../components/Zustaende";
import { useSprache } from "../i18n";

/* Antworten der Schnittstelle zur Freigabe. Namen folgen der Schnittstelle. */
interface FreigabeInfo {
  id: string;
  survey_id: string;
  created_at: string;
  revoked_at: string | null;
}

interface FreigabeNeu {
  id: string;
  path: string;
  privacy_jobs: number;
}

/*
 * Öffentliche Freigabe einer Erhebung für die Projektleitung. Die Adresse erscheint nur direkt
 * nach dem Anlegen, gespeichert ist allein ihr Hash. Widerrufen beendet den Zugang sofort.
 */
export function Freigabe({ erhebungId }: { erhebungId: string }) {
  const { t, sprache, zahl, datumZeit } = useSprache();
  const client = useQueryClient();
  const schluessel = ["erhebung", erhebungId, "freigaben"];
  const liste = useQuery({ queryKey: schluessel, queryFn: () => api<FreigabeInfo[]>(`/api/v1/surveys/${erhebungId}/shares`) });
  const [neu, setzeNeu] = useState<FreigabeNeu | null>(null);
  const [stand, kopieren] = useKopieren();
  const anlegen = useMutation({
    mutationFn: () => api<FreigabeNeu>(`/api/v1/surveys/${erhebungId}/shares`, { methode: "POST" }),
    onSuccess: (antwort) => {
      setzeNeu(antwort);
      void client.invalidateQueries({ queryKey: schluessel });
    },
  });
  const widerrufen = useMutation({
    mutationFn: (id: string) => api(`/api/v1/shares/${id}`, { methode: "DELETE" }),
    onSuccess: (_, id) => {
      if (neu?.id === id) setzeNeu(null);
      void client.invalidateQueries({ queryKey: schluessel });
    },
  });
  const adresse = neu ? new URL(neu.path, window.location.origin).toString() : "";
  const aktive = (liste.data ?? []).filter((f) => !f.revoked_at);
  const widerrufene = (liste.data ?? []).filter((f) => f.revoked_at);

  return (
    <div className="freigabe">
      <div className="freigabe-kopf">
        <div>
          <h2 className="titel-klein">{t("freigabe.titel")}</h2>
          <p className="freigabe-text">{t("freigabe.text")}</p>
        </div>
        <Knopf art="zweit" laedt={anlegen.isPending} onClick={() => anlegen.mutate()}>
          {t("freigabe.anlegen")}
        </Knopf>
      </div>
      {anlegen.isError && <Meldung art="fehler">{fehlerText(anlegen.error, sprache, t("freigabe.fehler"))}</Meldung>}
      {neu && (
        <div className="freigabe-neu">
          <Meldung art="warnung" titel={t("freigabe.einmal")}>
            {neu.privacy_jobs > 0
              ? t(neu.privacy_jobs === 1 ? "freigabe.pruefungEins" : "freigabe.pruefung", { anzahl: zahl(neu.privacy_jobs) })
              : t("freigabe.einmalText")}
          </Meldung>
          <div className="freigabe-adresse">
            <label className="nur-vorleser" htmlFor="freigabe-adresse">
              {t("freigabe.adresse")}
            </label>
            <input id="freigabe-adresse" className="eingabe" readOnly value={adresse} onFocus={(e) => e.currentTarget.select()} />
            <Knopf
              art="zweit"
              symbol={stand === "kopiert" ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
              onClick={() => kopieren(adresse)}
            >
              {stand === "kopiert" ? t("freigabe.kopiert") : t("freigabe.kopieren")}
            </Knopf>
            <a className="knopf" data-art="leise" href={adresse} target="_blank" rel="noreferrer">
              <ExternalLink aria-hidden="true" />
              {t("freigabe.oeffnen")}
            </a>
          </div>
          {stand === "fehler" && <p className="freigabe-text">{t("freigabe.kopierenFehler")}</p>}
        </div>
      )}
      {liste.isPending ? (
        <Skelett zeilen={2} hoehe={20} />
      ) : liste.isError ? (
        <FehlerZustand fehler={liste.error} erneut={() => void liste.refetch()} />
      ) : liste.data.length === 0 ? (
        <p className="freigabe-text">{t("freigabe.keine")}</p>
      ) : (
        <ul className="freigabe-liste">
          {[...aktive, ...widerrufene].map((f) => (
            <li key={f.id}>
              <span>{t("freigabe.angelegt", { zeit: datumZeit(f.created_at) })}</span>
              {f.revoked_at ? (
                <Abzeichen art="neutral">{t("freigabe.widerrufenAm", { zeit: datumZeit(f.revoked_at) })}</Abzeichen>
              ) : (
                <>
                  <Abzeichen art="erfolg">{t("freigabe.aktiv")}</Abzeichen>
                  <Knopf
                    art="leise"
                    groesse="klein"
                    symbol={<Link2Off aria-hidden="true" />}
                    laedt={widerrufen.isPending && widerrufen.variables === f.id}
                    onClick={() => widerrufen.mutate(f.id)}
                  >
                    {t("freigabe.widerrufen")}
                  </Knopf>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
      {widerrufen.isError && <Meldung art="fehler">{fehlerText(widerrufen.error, sprache, t("freigabe.fehler"))}</Meldung>}
    </div>
  );
}
