import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FolderOpen, Plus } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { api } from "../api/client";
import { useSitzung } from "../api/sitzung";
import { Auswahl, Knopf, Meldung, Textbereich, Textfeld } from "../components/Grundbausteine";
import { Dialog, Tabelle, type Spalte } from "../components/Struktur";
import { FehlerZustand, fehlerText, LeerZustand, Skelett } from "../components/Zustaende";
import type { Lizenz } from "../erhebung/Upload";
import { useSprache, type Schluessel } from "../i18n";

export interface Projekt {
  id: string;
  name: string;
  description: string;
  default_license: Lizenz;
  prior_enabled: boolean;
  candidate_list: string | null;
  created_at: string;
}

const LIZENZEN: Lizenz[] = ["CC-BY-4.0", "CC0-1.0", "CC-BY-SA-4.0", "intern"];

function NeuesProjekt({ offen, schliessen }: { offen: boolean; schliessen: () => void }) {
  const { t, sprache } = useSprache();
  const client = useQueryClient();
  const weiter = useNavigate();
  const [name, setzeName] = useState("");
  const [beschreibung, setzeBeschreibung] = useState("");
  const [lizenz, setzeLizenz] = useState<Lizenz>("CC-BY-4.0");
  const [urheber, setzeUrheber] = useState("");
  const anlegen = useMutation({
    mutationFn: () =>
      api<Projekt>("/api/v1/projects", {
        methode: "POST",
        body: {
          name: name.trim(),
          description: beschreibung.trim(),
          default_license: lizenz,
          default_creator: urheber.trim() || null,
        },
      }),
    onSuccess: (projekt) => {
      void client.invalidateQueries({ queryKey: ["projekte"] });
      schliessen();
      void weiter(`/projekte/${projekt.id}`);
    },
  });
  const senden = (e: FormEvent) => {
    e.preventDefault();
    if (name.trim()) anlegen.mutate();
  };
  return (
    <Dialog
      offen={offen}
      schliessen={schliessen}
      titel={t("projekt.neu")}
      fuss={
        <div className="reihe">
          <Knopf art="leise" onClick={schliessen}>
            {t("aktion.abbrechen")}
          </Knopf>
          <Knopf art="haupt" type="submit" form="neues-projekt" laedt={anlegen.isPending}>
            {t("projekt.anlegen")}
          </Knopf>
        </div>
      }
    >
      <form id="neues-projekt" className="formular" onSubmit={senden}>
        <Textfeld beschriftung={t("projekt.name")} value={name} onChange={(e) => setzeName(e.target.value)} required maxLength={200} />
        <Textbereich
          beschriftung={t("projekt.beschreibung")}
          value={beschreibung}
          onChange={(e) => setzeBeschreibung(e.target.value)}
          rows={3}
        />
        <Auswahl
          beschriftung={t("projekt.lizenz")}
          hilfe={t("projekt.lizenzHilfe")}
          value={lizenz}
          onChange={(e) => setzeLizenz(e.target.value as Lizenz)}
          optionen={LIZENZEN.map((l) => ({ wert: l, text: t(`lizenz.${l}` as Schluessel) }))}
        />
        <Textfeld beschriftung={t("upload.urheber")} value={urheber} onChange={(e) => setzeUrheber(e.target.value)} maxLength={200} />
        {anlegen.isError && <Meldung art="fehler">{fehlerText(anlegen.error, sprache, t("fehler.unbekannt"))}</Meldung>}
      </form>
    </Dialog>
  );
}

export function Projekte() {
  const { t, datum } = useSprache();
  const { hatRolle } = useSitzung();
  const [neu, setzeNeu] = useState(false);
  const abfrage = useQuery({
    queryKey: ["projekte"],
    queryFn: () => api<Projekt[]>("/api/v1/projects"),
  });
  const darfAnlegen = hatRolle("ADMIN");
  const spalten: Spalte<Projekt>[] = [
    {
      id: "name",
      titel: t("projekte.name"),
      wert: (p) => p.name,
      anzeige: (p) => <Link to={`/projekte/${p.id}`}>{p.name}</Link>,
    },
    {
      id: "beschreibung",
      titel: t("projekte.beschreibung"),
      wert: (p) => p.description,
      anzeige: (p) => p.description || <span className="leise">{t("projekte.ohneBeschreibung")}</span>,
      sortierbar: false,
    },
    {
      id: "angelegt",
      titel: t("projekte.angelegt"),
      wert: (p) => p.created_at,
      anzeige: (p) => datum(p.created_at),
    },
  ];
  const knopf = darfAnlegen && (
    <Knopf art="haupt" symbol={<Plus aria-hidden="true" />} onClick={() => setzeNeu(true)}>
      {t("projekt.neu")}
    </Knopf>
  );
  return (
    <div className="seite">
      <div className="seite-kopf">
        <h1>{t("projekte.titel")}</h1>
        {abfrage.data && abfrage.data.length > 0 && knopf}
      </div>
      {abfrage.isPending ? (
        <Skelett zeilen={4} hoehe={20} />
      ) : abfrage.isError ? (
        <FehlerZustand fehler={abfrage.error} erneut={() => void abfrage.refetch()} />
      ) : abfrage.data.length === 0 ? (
        <LeerZustand
          symbol={<FolderOpen aria-hidden="true" />}
          titel={t("projekte.keine")}
          text={darfAnlegen ? t("projekte.leerLeitung") : t("projekte.leer")}
          aktion={knopf || undefined}
        />
      ) : (
        <Tabelle
          spalten={spalten}
          zeilen={abfrage.data}
          schluessel={(p) => p.id}
          beschriftung={t("projekte.titel")}
          start={{ spalte: "name", richtung: "ascending" }}
        />
      )}
      {darfAnlegen && <NeuesProjekt offen={neu} schliessen={() => setzeNeu(false)} />}
    </div>
  );
}
