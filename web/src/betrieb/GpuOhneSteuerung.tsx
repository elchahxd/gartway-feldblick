import { Cpu, Gpu, Unplug } from "lucide-react";
import { Link } from "react-router";
import { useSprache } from "../i18n";
import { analyseWorte } from "../shell/AnalyseAnzeige";
import type { GpuZustand } from "./typen";

/*
 * Ohne Steuerung gibt es weder Sitzungen noch Budget. Die Tafel nennt stattdessen, wer die
 * Warteschlange GPU rechnet, mit denselben Wörtern wie die Anzeige im Kopf, und dieselbe Zahl
 * wartender Aufträge. Der Hinweis des Servers auf den fehlenden Worker steht hier nicht noch
 * einmal, die Erklärung der Betriebsart sagt dasselbe.
 */
export function GpuOhneSteuerung({ zustand }: { zustand: GpuZustand }) {
  const { t, zahl } = useSprache();
  const wartend = zustand.queue.gpu_queued ?? 0;
  const laufend = zustand.queue.gpu_running ?? 0;
  const rechnet = laufend > 0 && zustand.mode !== "kein_worker";
  const worte = analyseWorte({ mode: zustand.mode, state: rechnet ? "arbeitet" : "ungesteuert" }, t);
  const geraete = zustand.workers.map((w) => w.device).filter(Boolean).join(", ");
  return (
    <div className="betrieb-inhalt">
      <section className="tafel gpu-zustand" aria-labelledby="titel-gpu-zustand" data-betriebsart={zustand.mode} data-rechnet={rechnet || undefined}>
        <div className="abschnitt-kopf">
          <h2 id="titel-gpu-zustand">{t("betrieb.gpuZustand")}</h2>
          <span className="ergebnis-fein">{t("betrieb.gpuOhneSteuerung")}</span>
        </div>
        <div className="gpu-zustand-kern">
          {zustand.mode === "cpu" ? (
            <Cpu className="gpu-zustand-symbol" aria-hidden="true" />
          ) : zustand.mode === "kein_worker" ? (
            <Unplug className="gpu-zustand-symbol" aria-hidden="true" />
          ) : (
            <Gpu className="gpu-zustand-symbol" aria-hidden="true" />
          )}
          <div>
            <p className="gpu-zustand-wort" role="status">
              {worte.titel} {worte.zustand}
            </p>
            <p className="ergebnis-fein">
              {t(zustand.mode === "cpu" ? "betrieb.artCpu" : zustand.mode === "kein_worker" ? "betrieb.artKeinWorker" : "betrieb.artDauerhaft")}
            </p>
          </div>
        </div>
        <p className="ergebnis-fein">
          {t("betrieb.gpuOhneSteuerungText")} <Link to="/betrieb/warteschlange">{t("betrieb.zurWarteschlange")}</Link>
        </p>
      </section>
      <dl className="kennzahlen" aria-label={t("betrieb.gpuSchlangeKennzahlen")}>
        <div>
          <dt>{t("betrieb.gpuSchlangeWartend")}</dt>
          <dd>{zahl(wartend)}</dd>
        </div>
        <div>
          <dt>{t("betrieb.gpuSchlangeLaufend")}</dt>
          <dd>{zahl(laufend)}</dd>
        </div>
        <div>
          <dt>{t("betrieb.gpuWorker")}</dt>
          <dd>
            {zahl(zustand.workers.length)}
            {geraete && <span className="kennzahl-zusatz">{geraete}</span>}
          </dd>
        </div>
      </dl>
    </div>
  );
}
