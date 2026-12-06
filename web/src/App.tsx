import { QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { lazy, Suspense, useState, type ReactNode } from "react";
import { createBrowserRouter, Link, Navigate, RouterProvider, useLocation } from "react-router";
import { ApiFehler } from "./api/client";
import { SitzungsAnbieter, useSitzung, type Rolle } from "./api/sitzung";
import { LeerZustand, Skelett } from "./components/Zustaende";
import { SprachAnbieter, useSprache, type Sprache } from "./i18n";
import { Anmeldung } from "./pages/Anmeldung";
import { Begutachtung } from "./pages/Begutachtung";
import { Bericht } from "./pages/Bericht";
import { FallAnsicht } from "./pages/Fall";
import { Gestaltung } from "./pages/Gestaltung";
import { Erhebung } from "./pages/Erhebung";
import { ErhebungNeu } from "./pages/ErhebungNeu";
import { FeldErhebung, FeldStart, FeldZugang } from "./pages/Feld";
import { Foto } from "./pages/Foto";
import { HilfeUnsicherheit } from "./pages/HilfeUnsicherheit";
import { Oeffentlich } from "./pages/Oeffentlich";
import { Projekt } from "./pages/Projekt";
import { Projekte } from "./pages/Projekte";
import { PfadAnbieter } from "./shell/Pfad";
import { Anwendungsrahmen } from "./shell/Rahmen";

// Die Auswertung bringt die Diagrammbibliothek mit und wird erst bei Bedarf geladen.
const Auswertung = lazy(() => import("./pages/Auswertung").then((m) => ({ default: m.Auswertung })));
const Betrieb = lazy(() => import("./pages/Betrieb").then((m) => ({ default: m.Betrieb })));
const Entwickler = lazy(() => import("./pages/Entwickler").then((m) => ({ default: m.Entwickler })));
const Qualitaet = lazy(() => import("./pages/Qualitaet").then((m) => ({ default: m.Qualitaet })));
const QualitaetLauf = lazy(() => import("./pages/Qualitaet").then((m) => ({ default: m.QualitaetLauf })));
const QualitaetVergleich = lazy(() => import("./pages/Qualitaet").then((m) => ({ default: m.QualitaetVergleich })));
const QualitaetPruefsatz = lazy(() => import("./pages/Qualitaet").then((m) => ({ default: m.QualitaetPruefsatz })));
const QualitaetReifegrad = lazy(() => import("./pages/Qualitaet").then((m) => ({ default: m.QualitaetReifegrad })));
const QualitaetDokument = lazy(() => import("./pages/Qualitaet").then((m) => ({ default: m.QualitaetDokument })));

function Nachladen({ children }: { children: ReactNode }) {
  return (
    <Suspense
      fallback={
        <div className="seite" aria-busy="true">
          <Skelett zeilen={4} hoehe={24} />
        </div>
      }
    >
      {children}
    </Suspense>
  );
}

function Geschuetzt({ children, rolle = "CONTRIBUTOR" }: { children: ReactNode; rolle?: Rolle }) {
  const { konto, laedt, hatRolle } = useSitzung();
  const { t } = useSprache();
  const ort = useLocation();
  if (laedt) {
    return (
      <div className="seite" aria-busy="true">
        <Skelett zeilen={3} hoehe={20} />
      </div>
    );
  }
  if (!konto) return <Navigate to="/anmelden" replace state={{ von: ort.pathname + ort.search }} />;
  if (!hatRolle(rolle)) {
    return (
      <div className="seite">
        <LeerZustand titel={t("fehler.keinRecht")} aktion={<Link to="/">{t("fehler.zurueck")}</Link>} />
      </div>
    );
  }
  return <>{children}</>;
}

function NichtGefunden() {
  const { t } = useSprache();
  return (
    <div className="seite">
      <LeerZustand titel={t("fehler.nichtGefunden")} aktion={<Link to="/">{t("fehler.zurueck")}</Link>} />
    </div>
  );
}

export const ROUTEN = [
  { path: "/anmelden", element: <Anmeldung /> },
  // Öffentliche Leseansicht einer freigegebenen Erhebung, ohne Anmeldung.
  { path: "/oeffentlich/:zugang", element: <Oeffentlich /> },
  // Feldmodus mit eigenem Rahmen, installierbar und auch ohne Verbindung startbar.
  {
    path: "/feld",
    element: (
      <FeldZugang>
        <FeldStart />
      </FeldZugang>
    ),
  },
  {
    path: "/feld/:erhebungId",
    element: (
      <FeldZugang>
        <FeldErhebung />
      </FeldZugang>
    ),
  },
  {
    path: "/erhebungen/:erhebungId/bericht",
    element: (
      <Geschuetzt>
        <Bericht />
      </Geschuetzt>
    ),
  },
  {
    element: (
      <Geschuetzt>
        <PfadAnbieter>
          <Anwendungsrahmen />
        </PfadAnbieter>
      </Geschuetzt>
    ),
    children: [
      { index: true, element: <Navigate to="/projekte" replace /> },
      {
        path: "projekte",
        handle: { titel: "navi.projekte", ziel: "/projekte" },
        children: [
          { index: true, element: <Projekte /> },
          { path: ":projektId", element: <Projekt /> },
          {
            path: ":projektId/erhebungen/neu",
            element: (
              <Geschuetzt rolle="MANAGER">
                <ErhebungNeu />
              </Geschuetzt>
            ),
          },
        ],
      },
      {
        path: "erhebungen/:erhebungId",
        handle: { titel: "navi.projekte", ziel: "/projekte" },
        element: <Erhebung />,
      },
      {
        path: "erhebungen/:erhebungId/auswertung",
        handle: { titel: "navi.projekte", ziel: "/projekte" },
        element: (
          <Nachladen>
            <Auswertung />
          </Nachladen>
        ),
      },
      {
        path: "fotos/:fotoId",
        handle: { titel: "navi.projekte", ziel: "/projekte" },
        element: <Foto />,
      },
      {
        path: "begutachtung",
        handle: { titel: "navi.begutachtung", ziel: "/begutachtung" },
        element: (
          <Geschuetzt rolle="REVIEWER">
            <Begutachtung />
          </Geschuetzt>
        ),
      },
      {
        path: "begutachtung/:projektId/:fotoId/:vorhersageId",
        handle: { titel: "navi.begutachtung", ziel: "/begutachtung" },
        element: (
          <Geschuetzt rolle="REVIEWER">
            <FallAnsicht />
          </Geschuetzt>
        ),
      },
      { path: "hilfe/unsicherheit", element: <HilfeUnsicherheit /> },
      {
        path: "qualitaet/laeufe/:laufId",
        handle: { titel: "navi.qualitaet", ziel: "/qualitaet" },
        element: (
          <Nachladen>
            <QualitaetLauf />
          </Nachladen>
        ),
      },
      {
        path: "qualitaet/vergleich",
        handle: { titel: "navi.qualitaet", ziel: "/qualitaet" },
        element: (
          <Nachladen>
            <QualitaetVergleich />
          </Nachladen>
        ),
      },
      {
        path: "qualitaet/pruefsaetze/:pruefsatzId",
        handle: { titel: "navi.qualitaet", ziel: "/qualitaet" },
        element: (
          <Nachladen>
            <QualitaetPruefsatz />
          </Nachladen>
        ),
      },
      {
        path: "qualitaet/reifegrad/:ablauf",
        handle: { titel: "navi.qualitaet", ziel: "/qualitaet" },
        element: (
          <Nachladen>
            <QualitaetReifegrad />
          </Nachladen>
        ),
      },
      {
        path: "qualitaet/dokument",
        handle: { titel: "navi.qualitaet", ziel: "/qualitaet" },
        element: (
          <Nachladen>
            <QualitaetDokument />
          </Nachladen>
        ),
      },
      {
        path: "qualitaet/:bereich?",
        handle: { titel: "navi.qualitaet", ziel: "/qualitaet" },
        element: (
          <Nachladen>
            <Qualitaet />
          </Nachladen>
        ),
      },
      {
        path: "betrieb/:bereich?",
        handle: { titel: "navi.betrieb", ziel: "/betrieb" },
        element: (
          <Geschuetzt rolle="ADMIN">
            <Nachladen>
              <Betrieb />
            </Nachladen>
          </Geschuetzt>
        ),
      },
      {
        path: "entwickler",
        handle: { titel: "navi.schnittstelle" },
        element: (
          <Geschuetzt>
            <Nachladen>
              <Entwickler />
            </Nachladen>
          </Geschuetzt>
        ),
      },
      {
        path: "gestaltung",
        handle: { titel: "navi.gestaltung" },
        element: (
          <Geschuetzt rolle="ADMIN">
            <Gestaltung />
          </Geschuetzt>
        ),
      },
      { path: "*", element: <NichtGefunden /> },
    ],
  },
];

/* Eine abgelaufene Sitzung führt bei der nächsten Abfrage zurück zur Anmeldung. */
function neuerClient(): QueryClient {
  const client: QueryClient = new QueryClient({
    queryCache: new QueryCache({
      onError: (fehler) => {
        if (fehler instanceof ApiFehler && fehler.status === 401) client.setQueryData(["konto"], null);
      },
    }),
    defaultOptions: {
      queries: {
        retry: (anzahl, fehler) =>
          !(fehler instanceof ApiFehler && fehler.status >= 400 && fehler.status < 500) && anzahl < 2,
        refetchOnWindowFocus: false,
      },
    },
  });
  return client;
}

export function App({ sprache }: { sprache?: Sprache }) {
  const [client] = useState(neuerClient);
  const [router] = useState(() => createBrowserRouter(ROUTEN));
  return (
    <QueryClientProvider client={client}>
      <SprachAnbieter start={sprache}>
        <SitzungsAnbieter>
          <RouterProvider router={router} />
        </SitzungsAnbieter>
      </SprachAnbieter>
    </QueryClientProvider>
  );
}
