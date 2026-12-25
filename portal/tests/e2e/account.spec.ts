import { spawn, type ChildProcess } from "node:child_process";
import path from "node:path";
import { expect, test, type APIRequestContext } from "@playwright/test";

const GUEST_BANNER_TEXT =
  "Playing as Guest — progress will not be saved. Sign in with Google to save your progress to the cloud.";
const BANNED_SELECTOR =
  ".curved-footer, .curved-nav-ribbon, .curved-nav-svg, .shell-canvas-wrap, .shell-figure, .plate-rail, .hero-arc-layer, .plates-band";
const PORTAL_PORT = 3010;
const PORTAL_BASE = `http://127.0.0.1:${PORTAL_PORT}`;
const SERVICE_KEY = "test-service-role-key";
const ANON_KEY = "test-anon-key";
const ACCESS_TOKEN = "mock-valid-access-token";
const USER_ID = "11111111-1111-1111-1111-111111111111";
const STALE_LEASE = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa";

function buildSupabaseSessionCookie(): string {
  const session = {
    access_token: ACCESS_TOKEN,
    refresh_token: "mock-refresh-token",
    expires_in: 3600,
    expires_at: Math.floor(Date.now() / 1000) + 3600,
    token_type: "bearer",
    user: {
      id: USER_ID,
      aud: "authenticated",
      role: "authenticated",
      email: "player@example.com",
      app_metadata: { provider: "google", providers: ["google"] },
      user_metadata: { full_name: "Arcade Player" },
    },
  };
  return `base64-${Buffer.from(JSON.stringify(session), "utf8").toString("base64url")}`;
}

async function waitForHealth(request: APIRequestContext, url: string, timeoutMs = 20_000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const res = await request.get(url);
      if (res.ok()) return;
    } catch {
      // retry until ready
    }
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error(`Timed out waiting for ${url}`);
}

async function startMockSupabase(): Promise<{ proc: ChildProcess; port: number }> {
  const scriptPath = path.join(process.cwd(), "tests", "e2e", "mock_supabase_server.mjs");
  const proc = spawn(process.execPath, [scriptPath], {
    env: {
      ...process.env,
      MOCK_SUPABASE_PORT: "0",
      MOCK_SUPABASE_SERVICE_KEY: SERVICE_KEY,
      MOCK_SUPABASE_ANON_KEY: ANON_KEY,
      MOCK_ACCESS_TOKEN: ACCESS_TOKEN,
    },
    stdio: ["ignore", "pipe", "pipe"],
  });

  const port = await new Promise<number>((resolve, reject) => {
    const timeout = setTimeout(() => reject(new Error("Timed out starting mock Supabase")), 10_000);
    let output = "";
    proc.stdout?.on("data", (chunk: Buffer) => {
      output += chunk.toString("utf8");
      const match = output.match(/MOCK_SUPABASE_READY port=(\d+)/);
      if (match) {
        clearTimeout(timeout);
        resolve(Number(match[1]));
      }
    });
    proc.on("exit", (code) => {
      clearTimeout(timeout);
      reject(new Error(`Mock Supabase exited early with code ${code}`));
    });
  });

  return { proc, port };
}

test.describe("2010s Arcade — Account Dashboard & Save Restore (Slice 4B)", () => {
  test.describe.configure({ mode: "serial" });

  let mockProc: ChildProcess | null = null;
  let portalProc: ChildProcess | null = null;
  let mockBase = "";

  test.beforeAll(async ({ request }) => {
    const mock = await startMockSupabase();
    mockProc = mock.proc;
    mockBase = `http://127.0.0.1:${mock.port}`;

    const nextBin = path.join(process.cwd(), "node_modules", "next", "dist", "bin", "next");
    portalProc = spawn(process.execPath, [nextBin, "start", "-H", "127.0.0.1", "-p", String(PORTAL_PORT)], {
      cwd: process.cwd(),
      env: {
        ...process.env,
        SUPABASE_URL: mockBase,
        SUPABASE_ANON_KEY: ANON_KEY,
        SUPABASE_SERVICE_ROLE_KEY: SERVICE_KEY,
        APP_SECRET_KEY: "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
      },
      stdio: "ignore",
    });

    await waitForHealth(request, `${PORTAL_BASE}/account`, 25_000);
  });

  test.afterAll(() => {
    portalProc?.kill();
    mockProc?.kill();
    portalProc = null;
    mockProc = null;
  });

  test("signed-out /account shows editorial Google sign-in prompt, Guest caution banner, and zero overflow", async ({
    page,
    request,
  }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`${PORTAL_BASE}/account`);

    await expect(page.getByRole("heading", { level: 1, name: /account/i })).toBeVisible();
    await expect(page.getByTestId("guest-caution-banner")).toContainText(GUEST_BANNER_TEXT);
    await expect(page.getByRole("button", { name: /sign in with google/i })).toBeVisible();
    await expect(page.locator(BANNED_SELECTOR)).toHaveCount(0);
    await expect(page.getByText(/facebook/i)).toHaveCount(0);

    const desktopOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    );
    expect(desktopOverflow).toBeLessThanOrEqual(1);

    await page.setViewportSize({ width: 390, height: 844 });
    const mobileOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    );
    expect(mobileOverflow).toBeLessThanOrEqual(1);

    const unauthRestore = await request.post(`${PORTAL_BASE}/api/saves/social_empires/restore`, {
      data: { backupId: 101 },
    });
    expect(unauthRestore.status()).toBe(401);
  });

  test("authenticated /account renders saves with Last Played timestamps and executes 1-click restore safely", async ({
    page,
    context,
    request,
  }) => {
    await context.addCookies([
      {
        name: "sb-127-auth-token",
        value: buildSupabaseSessionCookie(),
        url: PORTAL_BASE,
        httpOnly: true,
        sameSite: "Lax",
      },
    ]);

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`${PORTAL_BASE}/account`);

    await expect(page.getByTestId("guest-caution-banner")).toHaveCount(0);
    await expect(page.getByText("Signed in as player@example.com")).toBeVisible();
    await expect(page.getByText("10000042")).toBeVisible();
    await expect(page.locator(BANNED_SELECTOR)).toHaveCount(0);

    // Shows only player's own saves (not other user's CityVille save) and strips raw save payloads.
    const seCard = page.locator("[data-testid='save-card-social_empires']");
    const swCard = page.locator("[data-testid='save-card-social_wars']");
    await expect(seCard).toBeVisible();
    await expect(swCard).toBeVisible();
    await expect(page.locator("[data-testid='save-card-cityville']")).toHaveCount(0);
    await expect(seCard).toContainText(/last played/i);
    await expect(swCard).toContainText(/last played/i);
    await expect(page.getByText("do-not-expose")).toHaveCount(0);
    await expect(page.getByText("backup-secret")).toHaveCount(0);

    // Verify desktop zero overflow.
    const desktopOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    );
    expect(desktopOverflow).toBeLessThanOrEqual(1);

    // 1-click restore backup #101 for Social Empires.
    const restoreBtn = seCard.locator("[data-testid='restore-backup-101']");
    await expect(restoreBtn).toBeVisible();
    await restoreBtn.click();

    await expect(page.getByRole("status")).toContainText(/restored/i);

    // Verify mock DB state: safety backup INSERT happened strictly BEFORE game_saves overwrite,
    // and stale lease UUID was replaced with a fresh non-null UUID.
    const dbState = (await (await request.get(`${mockBase}/__test__/db-state`)).json()) as {
      saves: Array<{
        user_id: string;
        game_slug: string;
        save_data: Record<string, unknown>;
        active_lease_id: string | null;
      }>;
      backups: Array<{ id: number; user_id: string; game_slug: string; save_data: Record<string, unknown> }>;
      op_log: Array<{ op: string; game_slug: string; save_data: Record<string, unknown>; active_lease_id?: string | null }>;
    };

    expect(dbState.op_log.length).toBeGreaterThanOrEqual(2);
    expect(dbState.op_log[0].op).toBe("insert_backup");
    expect(dbState.op_log[0].game_slug).toBe("social_empires");
    expect(dbState.op_log[0].save_data).toMatchObject({ food: 1200, level: 9 });
    expect(["update_save", "upsert_save"]).toContain(dbState.op_log[1].op);
    expect(dbState.op_log[1].game_slug).toBe("social_empires");
    expect(dbState.op_log[1].save_data).toEqual({ food: 500, level: 4 });

    const updatedSave = dbState.saves.find(
      (s) => s.user_id === USER_ID && s.game_slug === "social_empires",
    );
    expect(updatedSave?.save_data).toEqual({ food: 500, level: 4 });
    expect(updatedSave?.active_lease_id).not.toBeNull();
    expect(updatedSave?.active_lease_id).not.toBe(STALE_LEASE);

    // New safety backup row appears in UI after restore.
    const backupRows = seCard.locator("[data-testid^='backup-row-']");
    await expect(backupRows).toHaveCount(3);

    // Mobile zero overflow with authenticated dashboard rendered.
    await page.setViewportSize({ width: 390, height: 844 });
    const mobileOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    );
    expect(mobileOverflow).toBeLessThanOrEqual(1);
  });
});
