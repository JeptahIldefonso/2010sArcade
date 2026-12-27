import { describe, expect, it } from "vitest";
import { GAME_CATALOG, getGameBySlug } from "@/lib/catalog";

describe("game catalog", () => {
  it("keeps slugs and artwork paths unique", () => {
    const slugs = GAME_CATALOG.map((game) => game.slug);
    const covers = GAME_CATALOG.map((game) => game.cover);

    expect(new Set(slugs).size).toBe(slugs.length);
    expect(new Set(covers).size).toBe(covers.length);
    for (const game of GAME_CATALOG) {
      expect(game.slug).toMatch(/^[a-z0-9][a-z0-9_]*$/);
      // Covers must stay outside /games/<slug>/* because Caddy routes /games/* to game containers.
      expect(game.cover).toMatch(/^\/covers\/[a-z0-9_]+\.(svg|png|webp|jpg|jpeg)$/);
      expect(game.title.length).toBeGreaterThan(0);
      expect(game.genres.length).toBeGreaterThanOrEqual(2);
    }
  });

  it("lists the four Railway-bundled preservation titles and marks three playable", () => {
    expect(GAME_CATALOG.map((game) => game.slug)).toEqual([
      "social_empires",
      "social_wars",
      "empires_and_allies",
      "farmville_1",
    ]);

    const playable = GAME_CATALOG.filter((game) => game.status === "playable");
    expect(playable.map((game) => game.slug)).toEqual([
      "social_empires",
      "social_wars",
      "empires_and_allies",
    ]);
    for (const game of playable) {
      expect(game.statusLabel).toBe("Playable now");
    }

    const inPreservation = GAME_CATALOG.filter((game) => game.status === "in_preservation");
    expect(inPreservation.map((game) => game.slug)).toEqual(["farmville_1"]);
    for (const game of inPreservation) {
      expect(game.statusLabel).toBe("In preservation");
    }
  });

  it("resolves known slugs and rejects unknown or hidden ones", () => {
    expect(getGameBySlug("social_empires")?.title).toBe("Social Empires");
    expect(getGameBySlug("empires_and_allies")?.title).toBe("Empires & Allies");
    expect(getGameBySlug("farmville_1")?.title).toBe("FarmVille 1");
    expect(getGameBySlug("cityville")).toBeUndefined();
    expect(getGameBySlug("not-a-game")).toBeUndefined();
  });
});
