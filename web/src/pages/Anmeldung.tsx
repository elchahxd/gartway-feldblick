import { useState, type FormEvent } from "react";
import { Navigate, useLocation } from "react-router";
import { ApiFehler } from "../api/client";
import { bandText, useInstanz, useSitzung } from "../api/sitzung";
import { Knopf, Meldung, Textfeld } from "../components/Grundbausteine";
import { useSprache } from "../i18n";
import { Signet } from "../shell/Rahmen";

/*
 * Stichprobenplan als Linienzeichnung: ein Erhebungsgebiet, darüber ein gedrehtes Raster von
 * Probeflächen. Einige Flächen tragen Fotos, gestrichelt sind automatische Ergebnisse,
 * durchgezogen geprüfte. Die Zeichnung ist eine Illustration und zeigt keine echten Daten.
 */
function Stichprobenplan() {
  const flaechen: { x: number; y: number; art: "leer" | "auto" | "geprueft" }[] = [];
  for (let reihe = 0; reihe < 9; reihe += 1) {
    for (let spalte = 0; spalte < 12; spalte += 1) {
      const n = (reihe * 7 + spalte * 13) % 11;
      flaechen.push({
        x: 60 + spalte * 52,
        y: 80 + reihe * 52,
        art: n === 0 || n === 5 ? "geprueft" : n === 3 || n === 8 ? "auto" : "leer",
      });
    }
  }
  return (
    <svg className="anmeldung-raster" viewBox="0 0 720 620" preserveAspectRatio="xMidYMid meet" aria-hidden="true">
      <g transform="rotate(-8 360 310)">
        <path
          d="M40 120 C 120 40, 300 60, 420 70 S 690 60, 700 200 S 650 520, 520 560 S 150 600, 70 480 S -10 220, 40 120 Z"
          fill="none"
          stroke="currentColor"
          strokeOpacity="0.35"
          strokeWidth="1.2"
        />
        {flaechen.map((f, i) => (
          <rect
            key={i}
            x={f.x}
            y={f.y}
            width="18"
            height="18"
            rx="2"
            className={`plan-flaeche plan-${f.art}`}
            stroke="currentColor"
            strokeOpacity={f.art === "leer" ? 0.22 : 0.8}
            strokeDasharray={f.art === "auto" ? "3 2.5" : undefined}
            strokeWidth="1.2"
          />
        ))}
      </g>
    </svg>
  );
}

export function Anmeldung() {
  const { t, sprache } = useSprache();
  const { konto, anmelden } = useSitzung();
  const instanz = useInstanz();
  const ort = useLocation();
  const [email, setzeEmail] = useState("");
  const [passwort, setzePasswort] = useState("");
  const [laeuft, setzeLaeuft] = useState(false);
  const [fehler, setzeFehler] = useState<string | null>(null);
  if (konto) {
    const ziel = (ort.state as { von?: string } | null)?.von ?? "/";
    return <Navigate to={ziel} replace />;
  }
  const senden = async (e: FormEvent) => {
    e.preventDefault();
    setzeLaeuft(true);
    setzeFehler(null);
    try {
      await anmelden(email, passwort);
    } catch (f) {
      if (f instanceof ApiFehler && f.status === 429) setzeFehler(t("anmeldung.gesperrt"));
      else if (f instanceof ApiFehler && f.code === "netz") setzeFehler(t("fehler.netz"));
      else if (f instanceof ApiFehler && f.status === 401) setzeFehler(t("anmeldung.fehler"));
      else setzeFehler(f instanceof ApiFehler && f.meldung ? f.meldung[sprache] : t("fehler.unbekannt"));
    } finally {
      setzeLaeuft(false);
    }
  };
  const name = instanz.data?.instance_name ?? "Feldblick";
  return (
    <div className="anmeldung">
      {bandText(instanz.data, sprache) && (
        <section className="hinweisband anmeldung-band" aria-label={t("hinweisband.titel")}>
          {bandText(instanz.data, sprache)}
        </section>
      )}
      <aside className="anmeldung-bild" aria-label={t("anmeldung.bild")}>
        <Stichprobenplan />
        <p>{t("anmeldung.text")}</p>
      </aside>
      <main className="anmeldung-form">
        <div className="anmeldung-marke">
          <Signet logo={instanz.data?.logo_svg} />
          {name}
        </div>
        <form onSubmit={senden} noValidate>
          <h1>{t("anmeldung.titel")}</h1>
          {fehler && <Meldung art="fehler">{fehler}</Meldung>}
          <Textfeld
            beschriftung={t("anmeldung.email")}
            type="email"
            name="email"
            autoComplete="username"
            required
            value={email}
            onChange={(e) => setzeEmail(e.target.value)}
          />
          <Textfeld
            beschriftung={t("anmeldung.passwort")}
            type="password"
            name="passwort"
            autoComplete="current-password"
            required
            value={passwort}
            onChange={(e) => setzePasswort(e.target.value)}
          />
          <Knopf art="haupt" type="submit" laedt={laeuft}>
            {laeuft ? t("anmeldung.laeuft") : t("anmeldung.senden")}
          </Knopf>
        </form>
      </main>
    </div>
  );
}
