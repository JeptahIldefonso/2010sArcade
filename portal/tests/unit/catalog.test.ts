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
      expect(game.cover).toMatch(/^\/games\/[a-z0-9_]+\/cover\.(svg|png|webp|jpg|jpeg)$/);
      expect(game.title.length).toBeGreaterThan(0);
      expect(game.genres.length).toBeGreaterThanOrEqual(2);
    }
  });

  it("lists the documented preservation lineup and marks Social Empires, Social Wars, Empires & Allies, and FarmVille 1 playable", () => {
    expect(GAME_CATALOG.map((game) => game.slug)).toEqual([
      "social_empires",
      "social_wars",
      "empires_and_allies",
      "farmville_1",
      "cityville",
    ]);

    const playable = GAME_CATALOG.filter((game) => game.status === "playable");
    expect(playable.map((game) => game.slug)).toEqual([
      "social_empires",
      "social_wars",
      "empires_and_allies",
      "farmville_1",
    ]);
    for (const game of playable) {
      expect(game.statusLabel).toBe("Playable now");
    }
    for (const game of GAME_CATALOG.filter((entry) => entry.status !== "playable")) {
      expect(game.statusLabel).toBe("In preservation");
    }
  });

  it("resolves known slugs and rejects unknown ones", () => {
    expect(getGameBySlug("social_empires")?.title).toBe("Social Empires");
    expect(getGameBySlug("empires_and_allies")?.title).toBe("Empires & Allies");
    expect(getGameBySlug("farmville_1")?.title).toBe("FarmVille 1");
    expect(getGameBySlug("not-a-game")).toBeUndefined();
  });
});
