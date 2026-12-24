import { expect, test } from "@playwright/test";

const GUEST_BANNER_TEXT =
  "Playing as Guest — progress will not be saved. Sign in with Google to save your progress to the cloud.";

test.describe("2010s Arcade — Auth & Guest Mode", () => {
  test("shows 2010s Arcade branding, Google sign-in, Play as Guest, and no Facebook OAuth", async ({
    page,
  }) => {
    await page.goto("/");

    await expect(page.getByRole("heading", { name: "2010s Arcade" })).toBeVisible();
    await expect(page.getByRole("button", { name: /sign in with google/i })).toBeVisible();
    await expect(page.getByRole("button", { name: /play as guest/i })).toBeVisible();
    await expect(page.getByText(/facebook/i)).toHaveCount(0);
    await expect(page.getByRole("status")).toContainText(GUEST_BANNER_TEXT);
  });

  test("Play as Guest mints session cookie, keeps caution banner, and targets same-origin game route", async ({
    page,
    context,
  }) => {
    await page.goto("/");
    await page.getByRole("button", { name: /play as guest/i }).click();

    await expect(page.getByRole("status")).toContainText(GUEST_BANNER_TEXT);
    const frame = page.locator("iframe[data-testid='game-frame']");
    await expect(frame).toHaveAttribute("src", "/games/social_empires/");

    const cookies = await context.cookies();
    const sessionCookie = cookies.find((c) => c.name === "arcade_session");
    expect(sessionCookie).toBeDefined();
    expect(sessionCookie?.httpOnly).toBe(true);
    expect(sessionCookie?.sameSite).toBe("Lax");
    expect(sessionCookie?.secure).toBe(true);
  });
});
