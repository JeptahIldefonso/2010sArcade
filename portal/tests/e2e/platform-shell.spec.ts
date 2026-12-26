import { expect, test } from "@playwright/test";

const GAME_TITLES = [
  "Social Empires",
  "Social Wars",
  "Empires & Allies",
  "FarmVille 1",
  "CityVille",
] as const;

function titlePattern(title: string): RegExp {
  return new RegExp(title.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
}

test.describe("2010s Arcade — platform shell and game pages", () => {
  test("home renders a real header navbar, normal footer, catalog, and zero curved shell or ribbon", async ({
    page,
  }) => {
    await page.goto("/");

    await expect(page.getByRole("heading", { name: "2010s Arcade" })).toBeVisible();

    const primaryNav = page.getByRole("navigation", { name: "Primary" });
    await expect(primaryNav).toBeVisible();
    await expect(primaryNav.getByRole("link", { name: "Home" })).toBeVisible();
    await expect(primaryNav.getByRole("link", { name: "Games" })).toBeVisible();

    await primaryNav.getByRole("button", { name: /Titles/i }).click();
    const titlesPanel = page.locator("#titles-menu-panel");
    await expect(titlesPanel).toBeVisible();
    for (const title of GAME_TITLES) {
      await expect(titlesPanel.getByRole("link", { name: titlePattern(title) })).toBeVisible();
    }
    await page.keyboard.press("Escape");
    await expect(titlesPanel).toBeHidden();

    const footer = page.getByRole("contentinfo");
    await expect(footer).toBeVisible();
    for (const title of GAME_TITLES) {
      await expect(footer.getByRole("link", { name: titlePattern(title) })).toBeVisible();
    }

    await expect(page.locator(".game-card")).toHaveCount(5);
    await expect(page.locator(".game-card[data-status='playable']")).toHaveCount(5);
    await expect(page.locator(".game-card[data-status='playable']").nth(0)).toContainText(
      "Social Empires",
    );
    await expect(page.locator(".game-card[data-status='playable']").nth(1)).toContainText(
      "Social Wars",
    );
    await expect(page.locator(".game-card[data-status='playable']").nth(2)).toContainText(
      "Empires & Allies",
    );
    await expect(page.locator(".game-card[data-status='playable']").nth(3)).toContainText(
      "FarmVille 1",
    );
    await expect(page.locator(".game-card[data-status='playable']").nth(4)).toContainText(
      "CityVille",
    );

    await expect(
      page.locator(
        ".curved-footer, .curved-nav-ribbon, .curved-nav-svg, .shell-canvas-wrap, .shell-figure, .plate-rail, .hero-arc-layer, .plates-band",
      ),
    ).toHaveCount(0);
    await expect(page.getByText("Drag disc to bend")).toHaveCount(0);
    await expect(page.getByText("Plate navigation arc")).toHaveCount(0);
    await expect(page.getByText(/Curved Crease/)).toHaveCount(0);
  });

  test("games catalog filters, searches, sorts, and clears empty states", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("navigation", { name: "Primary" }).getByRole("link", { name: "Games" }).click();

    await expect(page).toHaveURL(/\/games$/);
    await expect(page.getByRole("heading", { level: 1, name: "Games" })).toBeVisible();
    await expect(page.locator(".game-card")).toHaveCount(5);

    await page.getByRole("button", { name: "Playable now" }).click();
    await expect(page.locator(".game-card")).toHaveCount(5);
    await expect(page.locator(".game-card").nth(0)).toContainText("CityVille");
    await expect(page.locator(".game-card").nth(1)).toContainText("Empires & Allies");
    await expect(page.locator(".game-card").nth(2)).toContainText("FarmVille 1");
    await expect(page.locator(".game-card").nth(3)).toContainText("Social Empires");
    await expect(page.locator(".game-card").nth(4)).toContainText("Social Wars");

    await page.getByRole("button", { name: "All", exact: true }).click();
    await page.getByLabel("Search games").fill("farm");
    await expect(page.locator(".game-card")).toHaveCount(1);
    await expect(page.locator(".game-card")).toContainText("FarmVille 1");

    await page.getByLabel("Search games").fill("zzzz-no-match");
    await expect(page.locator(".game-card")).toHaveCount(0);
    await expect(page.getByRole("heading", { name: /No games match/i })).toBeVisible();
    await page.getByRole("button", { name: /Clear filters/i }).click();
    await expect(page.locator(".game-card")).toHaveCount(5);

    await page.getByLabel("Sort games").selectOption("az");
    await expect(page.locator(".game-card").first()).toContainText("CityVille");
  });

  test("Social Empires module page launches Guest play in the portal stage", async ({ page }) => {
    await page.goto("/games");
    await page.locator(".game-card").filter({ hasText: "Social Empires" }).getByRole("link").click();

    await expect(page).toHaveURL(/\/game\/social_empires$/);
    await expect(page.getByRole("heading", { level: 1, name: "Social Empires" })).toBeVisible();

    const launchButton = page.getByRole("button", { name: "Play as Guest" });
    await expect(launchButton).toBeVisible();
    await launchButton.click();

    const frame = page.locator("iframe[data-testid='game-frame']");
    await expect(frame).toHaveAttribute("src", "/games/social_empires/");
    await expect(page.getByRole("status")).toContainText(
      "Playing as Guest — progress will not be saved. Sign in with Google to save your progress to the cloud.",
    );
  });

  test("active game stage isolates stacking context above paper-fiber-grain and suppresses grain overlay while playing", async ({
    page,
  }) => {
    await page.goto("/game/social_empires");

    const grain = page.locator(".paper-fiber-grain");
    await expect(grain).toHaveCount(1);
    const grainDisplayBefore = await grain.evaluate((el) => getComputedStyle(el).display);
    expect(grainDisplayBefore).not.toBe("none");

    await page.getByRole("button", { name: "Play as Guest" }).click();
    await expect(page.locator("iframe[data-testid='game-frame']")).toBeVisible();

    const playingMetrics = await page.evaluate(() => {
      const stageEl = document.querySelector(".game-stage");
      const grainEl = document.querySelector(".paper-fiber-grain");
      if (!stageEl || !grainEl) return null;
      const stageStyle = getComputedStyle(stageEl);
      const grainStyle = getComputedStyle(grainEl);
      return {
        stagePosition: stageStyle.position,
        stageZIndex: Number(stageStyle.zIndex),
        stageIsolation: stageStyle.isolation,
        grainDisplay: grainStyle.display,
      };
    });
    expect(playingMetrics).not.toBeNull();
    expect(playingMetrics?.stagePosition).toBe("relative");
    expect(playingMetrics?.stageZIndex).toBeGreaterThan(30);
    expect(playingMetrics?.stageIsolation).toBe("isolate");
    expect(playingMetrics?.grainDisplay).toBe("none");

    await page.getByRole("button", { name: /Exit game/i }).click();
    await expect(page.locator(".game-stage")).toHaveCount(0);
    const grainDisplayAfter = await grain.evaluate((el) => getComputedStyle(el).display);
    expect(grainDisplayAfter).not.toBe("none");
  });

  test("CityVille module page is playable and unknown slugs show 404", async ({ page }) => {
    await page.goto("/game/cityville");
    await expect(page.getByRole("heading", { level: 1, name: "CityVille" })).toBeVisible();
    await expect(page.getByText("Playable now").first()).toBeVisible();
    await expect(page.getByRole("button", { name: "Play as Guest" })).toBeVisible();

    await page.goto("/game/not-a-real-game");
    await expect(page.getByRole("heading", { name: "Game not found" })).toBeVisible();
    await expect(page.getByRole("link", { name: /Back to all games/i })).toBeVisible();
  });

  test.describe("mobile", () => {
    test.use({ viewport: { width: 390, height: 844 } });

    test("menu button opens a real navigation sheet with all games and no horizontal overflow", async ({
      page,
    }) => {
      await page.goto("/");

      const menuButton = page.getByRole("button", { name: /Open menu/i });
      await expect(menuButton).toBeVisible();
      await menuButton.click();

      const mobileNav = page.locator("#mobile-nav-panel");
      await expect(mobileNav).toBeVisible();
      for (const title of GAME_TITLES) {
        await expect(mobileNav.getByRole("link", { name: titlePattern(title) })).toBeVisible();
      }

      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - window.innerWidth,
      );
      expect(overflow).toBeLessThanOrEqual(1);

      await mobileNav.getByRole("link", { name: "Games", exact: true }).click();
      await expect(page).toHaveURL(/\/games$/);
      await expect(page.locator("#mobile-nav-panel")).toHaveCount(0);
    });
  });
});
