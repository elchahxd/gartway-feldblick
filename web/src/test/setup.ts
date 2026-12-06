import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

/* jsdom kennt keinen ResizeObserver. Die Bausteine messen nur, ein stiller Ersatz genügt. */
class StillerBeobachter {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver ??= StillerBeobachter as unknown as typeof ResizeObserver;

afterEach(() => {
  cleanup();
});
