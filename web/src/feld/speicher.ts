/*
 * Ablage des Feldmodus im Gerät (IndexedDB). "auftraege" hält die Fotos, die noch nicht beim
 * Server angekommen sind, samt Datei. "vorrat" hält die zuletzt geladenen Angaben zu Erhebungen
 * und Probeflächen, damit der Feldmodus auch ohne Verbindung öffnet.
 */

const NAME = "feldblick-feld";
const VERSION = 1;
const AUFTRAEGE = "auftraege";
const VORRAT = "vorrat";

let verbindung: Promise<IDBDatabase> | null = null;

function oeffnen(): Promise<IDBDatabase> {
  verbindung ??= new Promise((erfuellt, abgelehnt) => {
    const anfrage = indexedDB.open(NAME, VERSION);
    anfrage.onupgradeneeded = () => {
      const db = anfrage.result;
      if (!db.objectStoreNames.contains(AUFTRAEGE)) db.createObjectStore(AUFTRAEGE, { keyPath: "id" });
      if (!db.objectStoreNames.contains(VORRAT)) db.createObjectStore(VORRAT);
    };
    anfrage.onsuccess = () => erfuellt(anfrage.result);
    anfrage.onerror = () => {
      verbindung = null;
      abgelehnt(anfrage.error ?? new Error("indexeddb"));
    };
  });
  return verbindung;
}

async function vorgang<T>(
  ablage: string,
  modus: IDBTransactionMode,
  schritt: (speicher: IDBObjectStore) => IDBRequest<T>,
): Promise<T> {
  const db = await oeffnen();
  return new Promise((erfuellt, abgelehnt) => {
    const transaktion = db.transaction(ablage, modus);
    const anfrage = schritt(transaktion.objectStore(ablage));
    transaktion.oncomplete = () => erfuellt(anfrage.result);
    transaktion.onerror = () => abgelehnt(transaktion.error ?? new Error("indexeddb"));
    transaktion.onabort = () => abgelehnt(transaktion.error ?? new Error("indexeddb"));
  });
}

export function alleLesen<T>(): Promise<T[]> {
  return vorgang<T[]>(AUFTRAEGE, "readonly", (s) => s.getAll() as IDBRequest<T[]>);
}

export async function ablegen<T extends { id: string }>(auftrag: T): Promise<void> {
  await vorgang(AUFTRAEGE, "readwrite", (s) => s.put(auftrag));
}

export async function entfernen(id: string): Promise<void> {
  await vorgang(AUFTRAEGE, "readwrite", (s) => s.delete(id));
}

export async function vorratLesen<T>(schluessel: string): Promise<T | undefined> {
  return vorgang<T | undefined>(VORRAT, "readonly", (s) => s.get(schluessel) as IDBRequest<T | undefined>);
}

export async function vorratAblegen<T>(schluessel: string, wert: T): Promise<void> {
  await vorgang(VORRAT, "readwrite", (s) => s.put(wert, schluessel));
}
