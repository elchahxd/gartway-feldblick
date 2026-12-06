import { expect, test } from "@playwright/test";
import { anmelden, barrierefrei, fremdeAnfragen } from "./hilfen";

/* Muster-PDF aus einfachen PDF-Objekten, eine Seite je Liste von Zeilen, Helvetica mit WinAnsi. */
function musterPdf(seiten: string[][]): Buffer {
  const objekte: string[] = [];
  const kinder = seiten.map((_, i) => `${4 + 2 * i} 0 R`).join(" ");
  objekte.push("<< /Type /Catalog /Pages 2 0 R >>");
  objekte.push(`<< /Type /Pages /Kids [${kinder}] /Count ${seiten.length} >>`);
  objekte.push("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>");
  seiten.forEach((zeilen, i) => {
    objekte.push(
      `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents ${5 + 2 * i} 0 R >>`,
    );
    const strom = ["BT", "/F1 11 Tf", "14 TL", "56 780 Td", ...zeilen.map((z) => `(${z}) Tj T*`), "ET"].join("\n");
    objekte.push(`<< /Length ${strom.length} >>\nstream\n${strom}\nendstream`);
  });
  let ausgabe = "%PDF-1.4\n";
  const stellen: number[] = [];
  objekte.forEach((objekt, i) => {
    stellen.push(ausgabe.length);
    ausgabe += `${i + 1} 0 obj\n${objekt}\nendobj\n`;
  });
  const xref = ausgabe.length;
  ausgabe += `xref\n0 ${objekte.length + 1}\n0000000000 65535 f \n`;
  for (const stelle of stellen) ausgabe += `${String(stelle).padStart(10, "0")} 00000 n \n`;
  ausgabe += `trailer\n<< /Size ${objekte.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  // Latin-1 entspricht für die Zeichen der Zeilen WinAnsi, je Zeichen ein Byte.
  return Buffer.from(ausgabe, "latin1");
}

const PDF = musterPdf([
  ["Kartierbericht Grünland Saaletal 2024", "Der Bericht fasst die Kartierung der Wiesen zusammen."],
  ["Arten der frischen Wiesen", "Bellis perennis kommt im Saaletal auf frischen Wiesen regelmäßig vor."],
]);

test("Bericht hochladen, verarbeiten, durchsuchen und löschen", async ({ page, baseURL }) => {
  const fremd = fremdeAnfragen(page, baseURL ?? "");
  await anmelden(page, "administration");
  await page.getByRole("button", { name: "Neues Projekt" }).click();
  const dialog = page.getByRole("dialog", { name: "Neues Projekt" });
  await dialog.getByLabel("Name").fill("Berichte Saaletal");
  await dialog.getByRole("button", { name: "Projekt anlegen" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Berichte Saaletal" })).toBeVisible();

  await page.getByRole("tab", { name: "Berichte" }).click();
  await expect(page.getByText("Noch keine Berichte")).toBeVisible();
  await barrierefrei(page);

  // Ohne Datei, Herkunft und Nutzungsrecht bleibt der Bericht aus.
  await page.getByRole("button", { name: "Hochladen", exact: true }).click();
  await expect(page.getByText("Bitte eine PDF-Datei wählen.")).toBeVisible();
  await expect(page.getByText("Pflichtangabe")).toHaveCount(3);

  await page.getByLabel("PDF-Datei des Berichts").setInputFiles({ name: "kartierbericht.pdf", mimeType: "application/pdf", buffer: PDF });
  await page.getByLabel("Titel", { exact: true }).fill("Kartierbericht Grünland Saaletal 2024");
  await page.getByLabel("Herkunft", { exact: true }).fill("Landschaftspflegeverband Saaletal, 2024");
  await page.getByLabel("Nutzungsrecht", { exact: true }).fill("CC BY 4.0");
  await page.getByRole("button", { name: "Hochladen", exact: true }).click();
  await expect(page.getByText("Der Bericht ist hochgeladen und wird im Hintergrund verarbeitet.")).toBeVisible();

  const tabelle = page.getByRole("table", { name: "Berichte des Projekts" });
  await expect(tabelle.getByText("bereit")).toBeVisible({ timeout: 30_000 });
  await expect(tabelle.getByRole("row").nth(1)).toContainText("Landschaftspflegeverband Saaletal, 2024");
  await expect(tabelle.getByRole("row").nth(1)).toContainText("CC BY 4.0");

  await page.getByLabel("In Berichten suchen").fill("Bellis perennis");
  await page.getByRole("button", { name: "Suchen" }).click();
  await expect(page.getByText("Treffer aus Volltext und Vektorähnlichkeit, verknüpft nach Reciprocal Rank Fusion.")).toBeVisible();
  const treffer = page.locator(".berichte-treffer li").first();
  await expect(treffer).toContainText("Seite 2");
  await expect(treffer).toContainText("Rang 1 im Volltext");
  await barrierefrei(page);

  // Mit einem doppelten Bericht meldet die Seite den Grund.
  await page.getByLabel("PDF-Datei des Berichts").setInputFiles({ name: "kopie.pdf", mimeType: "application/pdf", buffer: PDF });
  await page.getByLabel("Titel", { exact: true }).fill("Kopie");
  await page.getByLabel("Herkunft", { exact: true }).fill("Kopie");
  await page.getByLabel("Nutzungsrecht", { exact: true }).fill("intern");
  await page.getByRole("button", { name: "Hochladen", exact: true }).click();
  await expect(page.getByText("Dieser Bericht liegt im Projekt bereits vor.")).toBeVisible();

  await page.getByRole("button", { name: "Kartierbericht Grünland Saaletal 2024 löschen" }).click();
  const loeschen = page.getByRole("dialog", { name: "Bericht löschen" });
  await expect(loeschen).toContainText("Beschreibungen, die ihn bereits zitieren, behalten ihre Zitate.");
  await loeschen.getByRole("button", { name: "Löschen", exact: true }).click();
  await expect(page.getByText("Noch keine Berichte")).toBeVisible();
  expect(fremd).toEqual([]);
});
