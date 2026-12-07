import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ClipboardList, Plus, UserPlus } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";
import { api } from "../api/client";
import { useSitzung } from "../api/sitzung";
import { Abzeichen, Knopf, Meldung, Textfeld } from "../components/Grundbausteine";
import { Reiter, Tabelle, type Spalte } from "../components/Struktur";
import { FehlerZustand, fehlerText, LeerZustand, Skelett } from "../components/Zustaende";
import { useSprache, type Schluessel } from "../i18n";
import { ProjektListe } from "../foto/Artengruppen";
import { Berichte } from "../projekt/Berichte";
import { useBrotkrumen } from "../shell/Pfad";
import type { Projekt as ProjektDaten } from "./Projekte";

export interface Erhebung {
  id: string;
  project_id: string;
  name: string;
  description: string;
  start_date: string | null;
  end_date: string | null;
  area: GeoJSON.MultiPolygon | null;
  method: "FREE" | "QUADRAT" | "TRANSECT" | "AERIAL";
  sampling_design: "RANDOM" | "SYSTEMATIC" | "OPPORTUNISTIC";
  plot_size_m2: number | null;
  total_area_m2: number | null;
  observers: string[];
  protocol: Record<string, unknown>;
  sampling_plan: Record<string, unknown>;
  status: "PLANNED" | "RUNNING" | "CLOSED";
  plots: number;
  photos: number;
  captured_from: string | null;
  captured_to: string | null;
  cameras: string[];
  created_at: string;
}

interface Mitglied {
  account_id: string;
  email: string;
  display_name: string | null;
  roles: string[];
  added_at: string;
}

export function statusArt(status: Erhebung["status"]): "neutral" | "hinweis" | "erfolg" {
  return status === "RUNNING" ? "hinweis" : status === "CLOSED" ? "erfolg" : "neutral";
}

function Mitglieder({ projektId, darfVerwalten }: { projektId: string; darfVerwalten: boolean }) {
  const { t, datum, sprache } = useSprache();
  const client = useQueryClient();
  const [email, setzeEmail] = useState("");
  const abfrage = useQuery({
    queryKey: ["projekt", projektId, "mitglieder"],
    queryFn: () => api<Mitglied[]>(`/api/v1/projects/${projektId}/members`),
  });
  const hinzufuegen = useMutation({
    mutationFn: () =>
      api<Mitglied[]>(`/api/v1/projects/${projektId}/members`, { methode: "POST", body: { email: email.trim() } }),
    onSuccess: (liste) => {
      client.setQueryData(["projekt", projektId, "mitglieder"], liste);
      setzeEmail("");
    },
  });
  const senden = (e: FormEvent) => {
    e.preventDefault();
    if (email.trim()) hinzufuegen.mutate();
  };
  const spalten: Spalte<Mitglied>[] = [
    { id: "name", titel: t("mitglieder.name"), wert: (m) => m.display_name ?? m.email },
    { id: "email", titel: t("mitglieder.email"), wert: (m) => m.email },
    {
      id: "rollen",
      titel: t("mitglieder.rollen"),
      wert: (m) => m.roles.join(", "),
      anzeige: (m) => m.roles.map((r) => t(`rolle.${r}` as Schluessel)).join(", "),
      sortierbar: false,
    },
    { id: "seit", titel: t("mitglieder.seit"), wert: (m) => m.added_at, anzeige: (m) => datum(m.added_at) },
  ];
  return (
    <div className="stapel">
      {darfVerwalten && (
        <form className="reihe-formular" onSubmit={senden}>
          <Textfeld
            beschriftung={t("mitglieder.hinzufuegen")}
            hilfe={t("mitglieder.hilfe")}
            type="email"
            value={email}
            onChange={(e) => setzeEmail(e.target.value)}
            autoComplete="off"
          />
          <Knopf type="submit" symbol={<UserPlus aria-hidden="true" />} laedt={hinzufuegen.isPending}>
            {t("mitglieder.einladen")}
          </Knopf>
        </form>
      )}
      {hinzufuegen.isError && (
        <Meldung art="fehler">{fehlerText(hinzufuegen.error, sprache, t("fehler.unbekannt"))}</Meldung>
      )}
      {abfrage.isPending ? (
        <Skelett zeilen={3} hoehe={20} />
      ) : abfrage.isError ? (
        <FehlerZustand fehler={abfrage.error} erneut={() => void abfrage.refetch()} />
      ) : (
        <Tabelle spalten={spalten} zeilen={abfrage.data} schluessel={(m) => m.account_id} beschriftung={t("mitglieder.titel")} />
      )}
    </div>
  );
}

export function Projekt() {
  const { projektId = "" } = useParams();
  const { t, datum, zahl } = useSprache();
  const { hatRolle } = useSitzung();
  const [reiter, setzeReiter] = useState("erhebungen");
  const projekt = useQuery({
    queryKey: ["projekt", projektId],
    queryFn: () => api<ProjektDaten>(`/api/v1/projects/${projektId}`),
  });
  const erhebungen = useQuery({
    queryKey: ["projekt", projektId, "erhebungen"],
    queryFn: () => api<Erhebung[]>(`/api/v1/projects/${projektId}/surveys`),
  });
  useBrotkrumen(projekt.data ? [{ text: projekt.data.name }] : []);
  const leitung = hatRolle("MANAGER");

  if (projekt.isPending) {
    return (
      <div className="seite" aria-busy="true">
        <Skelett zeilen={1} hoehe={32} />
        <Skelett zeilen={4} hoehe={20} />
      </div>
    );
  }
  if (projekt.isError) {
    return (
      <div className="seite">
        <FehlerZustand fehler={projekt.error} erneut={() => void projekt.refetch()} />
      </div>
    );
  }
  const liste = erhebungen.data ?? [];
  const fotos = liste.reduce((s, e) => s + e.photos, 0);
  const flaechen = liste.reduce((s, e) => s + e.plots, 0);
  const neueErhebung = leitung && (
    <Link className="knopf" data-art="haupt" to={`/projekte/${projektId}/erhebungen/neu`}>
      <Plus aria-hidden="true" />
      {t("erhebung.neu")}
    </Link>
  );
  const spalten: Spalte<Erhebung>[] = [
    {
      id: "name",
      titel: t("erhebung.name"),
      wert: (e) => e.name,
      anzeige: (e) => <Link to={`/erhebungen/${e.id}`}>{e.name}</Link>,
    },
    {
      id: "methode",
      titel: t("erhebung.methode"),
      wert: (e) => t(`methode.${e.method}` as Schluessel),
    },
    {
      id: "status",
      titel: t("erhebung.status"),
      wert: (e) => e.status,
      anzeige: (e) => <Abzeichen art={statusArt(e.status)}>{t(`erhebungsstatus.${e.status}` as Schluessel)}</Abzeichen>,
    },
    {
      id: "zeitraum",
      titel: t("erhebung.zeitraum"),
      wert: (e) => e.start_date,
      anzeige: (e) =>
        e.start_date
          ? e.end_date
            ? t("allgemein.zeitraum", { von: datum(e.start_date), bis: datum(e.end_date) })
            : t("allgemein.ab", { von: datum(e.start_date) })
          : t("allgemein.offen"),
    },
    { id: "flaechen", titel: t("erhebung.probeflaechen"), wert: (e) => e.plots, zahl: true },
    { id: "fotos", titel: t("erhebung.fotos"), wert: (e) => e.photos, zahl: true },
  ];
  return (
    <div className="seite">
      <div className="seite-kopf">
        <div>
          <h1>{projekt.data.name}</h1>
          {projekt.data.description && <p className="seite-unterzeile">{projekt.data.description}</p>}
        </div>
        {neueErhebung}
      </div>
      <dl className="kennzahlen" aria-label={t("projekt.kennzahlen")}>
        <div>
          <dt>{t("projekt.erhebungen")}</dt>
          <dd>{erhebungen.data ? zahl(liste.length) : "…"}</dd>
        </div>
        <div>
          <dt>{t("erhebung.probeflaechen")}</dt>
          <dd>{erhebungen.data ? zahl(flaechen) : "…"}</dd>
        </div>
        <div>
          <dt>{t("erhebung.fotos")}</dt>
          <dd>{erhebungen.data ? zahl(fotos) : "…"}</dd>
        </div>
        <div>
          <dt>{t("projekt.lizenz")}</dt>
          <dd>{t(`lizenz.${projekt.data.default_license}` as Schluessel)}</dd>
        </div>
        <div>
          <dt>{t("projekt.vorwissen")}</dt>
          <dd>{projekt.data.prior_enabled ? t("allgemein.an") : t("allgemein.aus")}</dd>
        </div>
        <div>
          <dt>{t("projekte.angelegt")}</dt>
          <dd>{datum(projekt.data.created_at)}</dd>
        </div>
      </dl>
      <Reiter
        beschriftung={t("projekt.bereiche")}
        aktiv={reiter}
        wechsel={setzeReiter}
        eintraege={[
          {
            id: "erhebungen",
            titel: t("projekt.erhebungen"),
            zahl: erhebungen.data?.length,
            inhalt: erhebungen.isPending ? (
              <Skelett zeilen={3} hoehe={20} />
            ) : erhebungen.isError ? (
              <FehlerZustand fehler={erhebungen.error} erneut={() => void erhebungen.refetch()} />
            ) : liste.length === 0 ? (
              <LeerZustand
                symbol={<ClipboardList aria-hidden="true" />}
                titel={t("erhebung.keine")}
                text={leitung ? t("erhebung.leerLeitung") : t("erhebung.leer")}
                aktion={neueErhebung || undefined}
              />
            ) : (
              <Tabelle
                spalten={spalten}
                zeilen={liste}
                schluessel={(e) => e.id}
                beschriftung={t("projekt.erhebungen")}
                start={{ spalte: "zeitraum", richtung: "descending" }}
              />
            ),
          },
          {
            id: "berichte",
            titel: t("berichte.reiter"),
            inhalt: <Berichte projektId={projektId} darfVerwalten={leitung} />,
          },
          {
            id: "mitglieder",
            titel: t("mitglieder.titel"),
            inhalt: <Mitglieder projektId={projektId} darfVerwalten={leitung} />,
          },
          {
            id: "artbestimmung",
            titel: t("artengruppe.reiter"),
            inhalt: <ProjektListe projekt={projekt.data} darfAendern={leitung} />,
          },
        ]}
      />
    </div>
  );
}
