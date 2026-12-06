import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api/client";
import { Knopf, Kontrollkasten, Meldung, Textfeld } from "../components/Grundbausteine";
import { Dialog } from "../components/Struktur";
import { fehlerText, Skelett } from "../components/Zustaende";
import { useSprache, type Schluessel } from "../i18n";
import type { Projekt } from "../pages/Projekte";

/* Legt einen eigenen API-Schlüssel an. Das Geheimnis erscheint genau einmal. */
export function EigenerSchluessel({ offen, schliessen }: { offen: boolean; schliessen: () => void }) {
  const { t, sprache } = useSprache();
  const client = useQueryClient();
  const projekte = useQuery({ queryKey: ["projekte"], queryFn: () => api<Projekt[]>("/api/v1/projects"), enabled: offen });
  const [name, setzeName] = useState("");
  const [gewaehlt, setzeGewaehlt] = useState<string[]>([]);
  const [rechte, setzeRechte] = useState<string[]>(["lesen"]);
  const [tage, setzeTage] = useState("365");
  const [grenze, setzeGrenze] = useState("60");
  const [geheim, setzeGeheim] = useState<string | null>(null);
  const anlegen = useMutation({
    mutationFn: () => api<{ secret: string }>("/api/v1/api-keys", { methode: "POST", body: { name, project_ids: gewaehlt, scopes: rechte, days: Number(tage), per_minute: Number(grenze) } }),
    onSuccess: (ergebnis) => {
      setzeGeheim(ergebnis.secret);
      void client.invalidateQueries({ queryKey: ["betrieb", "schluessel"] });
      void client.invalidateQueries({ queryKey: ["entwickler", "schluessel"] });
    },
  });
  const zu = () => {
    setzeGeheim(null);
    setzeName("");
    setzeGewaehlt([]);
    schliessen();
  };
  const umschalten = (liste: string[], wert: string) => (liste.includes(wert) ? liste.filter((w) => w !== wert) : [...liste, wert]);
  return (
    <Dialog
      offen={offen}
      schliessen={zu}
      titel={t("betrieb.schluesselAnlegen")}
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
            <Knopf art="haupt" disabled={!name.trim() || !gewaehlt.length || !rechte.length || !(Number(grenze) >= 1) || !(Number(tage) >= 1)} laedt={anlegen.isPending} onClick={() => anlegen.mutate()}>
              {t("betrieb.anlegen")}
            </Knopf>
          </>
        )
      }
    >
      {geheim ? (
        <div className="abschnitt">
          <Meldung art="warnung">{t("betrieb.schluesselEinmal")}</Meldung>
          <pre className="befehl schluessel-geheim">
            <code>{geheim}</code>
          </pre>
        </div>
      ) : (
        <div className="formular-raster formular-schmal">
          <Textfeld beschriftung={t("betrieb.schluesselName")} value={name} onChange={(e) => setzeName(e.target.value)} />
          <fieldset className="auswahlgruppe">
            <legend>{t("betrieb.schluesselProjekte")}</legend>
            {projekte.isPending ? (
              <Skelett zeilen={2} hoehe={16} />
            ) : (
              (projekte.data ?? []).map((p) => (
                <Kontrollkasten key={p.id} beschriftung={p.name} checked={gewaehlt.includes(p.id)} onChange={() => setzeGewaehlt((g) => umschalten(g, p.id))} />
              ))
            )}
          </fieldset>
          <fieldset className="auswahlgruppe">
            <legend>{t("betrieb.schluesselRechte")}</legend>
            {["lesen", "auftraege"].map((r) => (
              <Kontrollkasten key={r} beschriftung={t(`betrieb.recht_${r}` as Schluessel)} checked={rechte.includes(r)} onChange={() => setzeRechte((alt) => umschalten(alt, r))} />
            ))}
          </fieldset>
          <Textfeld beschriftung={t("betrieb.schluesselTage")} inputMode="numeric" value={tage} onChange={(e) => setzeTage(e.target.value)} />
          <Textfeld beschriftung={t("entwickler.grenze")} hilfe={t("entwickler.grenzeHilfe")} inputMode="numeric" value={grenze} onChange={(e) => setzeGrenze(e.target.value)} />
          {anlegen.isError && <Meldung art="fehler">{fehlerText(anlegen.error, sprache, t("betrieb.speichernFehler"))}</Meldung>}
        </div>
      )}
    </Dialog>
  );
}
