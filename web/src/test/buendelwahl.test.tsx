import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SprachAnbieter } from "../i18n";
import { Buendelwahl, type Wahleintrag } from "../karte/Buendelwahl";

/*
 * Auswahl der Fotos eines Bündels am selben Ort. Die Karte selbst braucht WebGL und ist im
 * Browsertest geprüft, hier steht die Liste für sich.
 */

const SIEBEN: Wahleintrag[] = Array.from({ length: 7 }, (_, i) => ({
  schluessel: `f${i + 1}`,
  name: `saum-${i + 1}.jpg`,
  bild: `/api/v1/photos/f${i + 1}/image/klein`,
  zusatz: i === 3 ? "Zur Prüfung" : "Ausgewertet",
}));

function zeige(eigenschaften: Partial<Parameters<typeof Buendelwahl>[0]> = {}) {
  const waehlen = vi.fn();
  const schliessen = vi.fn();
  const ergebnis = render(
    <SprachAnbieter start="de">
      <Buendelwahl titel="7 Fotos an diesem Ort" eintraege={SIEBEN} waehlen={waehlen} schliessen={schliessen} {...eigenschaften} />
    </SprachAnbieter>,
  );
  const dialog = screen.getByRole("dialog", { name: "7 Fotos an diesem Ort" });
  const eintraege = within(within(dialog).getByRole("list")).getAllByRole("button");
  return { ...ergebnis, waehlen, schliessen, dialog, eintraege };
}

describe("Auswahl der Fotos eines Bündels", () => {
  it("führt jedes der sieben Fotos mit Vorschaubild, Name und Status", () => {
    const { eintraege } = zeige();
    expect(eintraege).toHaveLength(7);
    eintraege.forEach((eintrag, i) => {
      expect(within(eintrag).getByText(`saum-${i + 1}.jpg`)).toBeTruthy();
      expect(eintrag.querySelector("img")?.getAttribute("src")).toBe(`/api/v1/photos/f${i + 1}/image/klein`);
      expect(within(eintrag).getByText(i === 3 ? "Zur Prüfung" : "Ausgewertet")).toBeTruthy();
    });
  });

  it("wählt jedes der sieben Fotos", () => {
    const { eintraege, waehlen } = zeige();
    eintraege.forEach((eintrag) => fireEvent.click(eintrag));
    expect(waehlen.mock.calls.map((aufruf) => aufruf[0] as string)).toEqual(["f1", "f2", "f3", "f4", "f5", "f6", "f7"]);
  });

  it("setzt den Fokus beim Öffnen auf den ersten Eintrag", () => {
    const { eintraege } = zeige();
    expect(document.activeElement).toBe(eintraege[0]);
  });

  it("setzt den Fokus beim Öffnen auf das gewählte Foto und kennzeichnet es", () => {
    const { eintraege } = zeige({ markiert: "f5" });
    expect(document.activeElement).toBe(eintraege[4]);
    expect(eintraege[4]?.getAttribute("aria-current")).toBe("true");
    expect(eintraege.filter((e) => e.hasAttribute("aria-current"))).toHaveLength(1);
  });

  it("wechselt den Eintrag mit den Pfeiltasten und springt mit Pos1 und Ende", () => {
    const { eintraege } = zeige();
    const taste = (key: string) => fireEvent.keyDown(document.activeElement ?? document.body, { key });
    taste("ArrowDown");
    expect(document.activeElement).toBe(eintraege[1]);
    taste("ArrowDown");
    expect(document.activeElement).toBe(eintraege[2]);
    taste("ArrowUp");
    expect(document.activeElement).toBe(eintraege[1]);
    taste("End");
    expect(document.activeElement).toBe(eintraege[6]);
    taste("ArrowDown");
    expect(document.activeElement).toBe(eintraege[6]);
    taste("Home");
    expect(document.activeElement).toBe(eintraege[0]);
    taste("ArrowUp");
    expect(document.activeElement).toBe(eintraege[0]);
  });

  it("erreicht mit der Tastatur allein jedes der sieben Fotos", () => {
    const { eintraege } = zeige();
    const erreicht: (string | null)[] = [];
    for (let i = 0; i < eintraege.length; i += 1) {
      erreicht.push((document.activeElement as HTMLElement).textContent);
      fireEvent.keyDown(document.activeElement ?? document.body, { key: "ArrowDown" });
    }
    expect(erreicht).toHaveLength(7);
    expect(new Set(erreicht).size).toBe(7);
  });

  it("schließt mit Escape und gibt die Taste nicht an die Seite weiter", () => {
    const aussen = vi.fn();
    const { schliessen, eintraege } = zeige();
    document.body.addEventListener("keydown", aussen);
    fireEvent.keyDown(eintraege[2] as HTMLElement, { key: "Escape" });
    document.body.removeEventListener("keydown", aussen);
    expect(schliessen).toHaveBeenCalledTimes(1);
    expect(aussen).not.toHaveBeenCalled();
  });

  it("schließt über die Schaltfläche im Kopf", () => {
    const { schliessen, dialog } = zeige();
    fireEvent.click(within(dialog).getByRole("button", { name: "Schließen" }));
    expect(schliessen).toHaveBeenCalledTimes(1);
  });

  it("zeigt ohne Vorschaubild einen Platzhalter gleicher Größe", () => {
    const { eintraege } = zeige({ eintraege: [{ schluessel: "x", name: "ohne-bild.jpg" }], titel: "7 Fotos an diesem Ort" });
    expect(eintraege).toHaveLength(1);
    expect(eintraege[0]?.querySelector("img")).toBeNull();
    expect(eintraege[0]?.querySelector(".karten-wahl-ohne-bild")).not.toBeNull();
  });
});
