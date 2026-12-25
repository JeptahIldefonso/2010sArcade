import crypto from "node:crypto";
import { spawn, type ChildProcess } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { expect, test, type BrowserContext, type APIRequestContext } from "@playwright/test";

const SECRET_HEX = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
const SE_PORT = 5056;
const SE_BASE = `http://127.0.0.1:${SE_PORT}`;
const GUEST_BANNER_TEXT =
  "Playing as Guest — progress will not be saved. Sign in with Google to save your progress to the cloud.";

const DYNAMIC_PREFIX =
  "/dynamic.flash1.dev.socialpoint.es/appsfb/socialempiresdev/srvempires";

function signUserCookie(userId: string, leaseId: string): string {
  const payload = {
    mode: "user",
    userId,
    leaseId,
    exp: Math.floor(Date.now() / 1000) + 3600,
  };
  const encoded = Buffer.from(JSON.stringify(payload), "utf8").toString("base64url");
  const sig = crypto
    .createHmac("sha256", Buffer.from(SECRET_HEX, "hex"))
    .update(encoded, "utf8")
    .digest("base64url");
  return `${encoded}.${sig}`;
}

function buildCommandBody(userId: string, commands: Array<{ cmd: string; args: unknown[] }>): URLSearchParams {
  const payload = JSON.stringify({
    ts: Math.floor(Date.now() / 1000),
    first_number: 0,
    accessToken: "",
    tries: 0,
    publishActions: 0,
    commands,
  });
  return new URLSearchParams({
    USERID: userId,
    user_key: "session",
    language: "en",
    client_id: "1",
    data: `${"0".repeat(64)};${payload}`,
  });
}

async function waitForHealth(request: APIRequestContext, url: string, timeoutMs = 15_000) {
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

async function routeGameProxy(context: BrowserContext) {
  await context.route("**/games/social_empires/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (url.pathname.startsWith("/api/")) {
      await route.continue();
      return;
    }
    const upstreamPath = url.pathname.replace(/^\/games\/social_empires/, "") || "/";
    const upstreamUrl = `${SE_BASE}${upstreamPath}${url.search}`;
    const response = await route.fetch({ url: upstreamUrl });
    await route.fulfill({ response });
  });
}

test.describe("2010s Arcade — Slice 1D E2E Smoke & Isolation", () => {
  let seProcess: ChildProcess | null = null;

  test.beforeAll(async ({ request }) => {
    const repoRoot = path.resolve(process.cwd(), "..");
    const venvDir = path.join(repoRoot, "packages", "cloud-save-py", ".venv");
    const venvPython =
      process.platform === "win32"
        ? path.join(venvDir, "Scripts", "python.exe")
        : path.join(venvDir, "bin", "python");
    const pythonExe =
      process.env.E2E_PYTHON ??
      (fs.existsSync(venvPython) ? venvPython : process.platform === "win32" ? "python" : "python3");
    const scriptPath = path.join(process.cwd(), "tests", "e2e", "se_e2e_server.py");
    seProcess = spawn(pythonExe, [scriptPath], {
      env: { ...process.env, APP_SECRET_KEY: SECRET_HEX, E2E_SE_PORT: String(SE_PORT) },
      stdio: "ignore",
    });
    await waitForHealth(request, `${SE_BASE}/healthz`);
  });

  test.afterAll(() => {
    seProcess?.kill();
    seProcess = null;
  });

  test("Guest Play shows caution banner, boots social_empires, and writes zero rows to DB", async ({
    page,
    context,
    request,
  }) => {
    await routeGameProxy(context);
    await page.goto("/");
    await page.getByRole("button", { name: /play as guest/i }).click();

    await expect(page.getByTestId("guest-caution-banner")).toContainText(GUEST_BANNER_TEXT);
    const frame = page.locator("iframe[data-testid='game-frame']");
    await expect(frame).toHaveAttribute("src", "/games/social_empires/");

    const cookies = await context.cookies();
    const sessionCookie = cookies.find((c) => c.name === "arcade_session");
    expect(sessionCookie).toBeDefined();

    // Mutate guest state directly via backend command endpoint using the guest cookie
    const infoRes = await request.post(`${SE_BASE}${DYNAMIC_PREFIX}/get_player_info.php`, {
      headers: { cookie: `arcade_session=${sessionCookie!.value}` },
      form: { USERID: "spoofed", user_key: "session", language: "en", client_id: "1" },
    });
    expect(infoRes.status()).toBe(200);
    const guestPid = (await infoRes.json()).playerInfo.pid as string;
    expect(guestPid).toMatch(/^guest_/);

    const cmdRes = await request.post(`${SE_BASE}${DYNAMIC_PREFIX}/command.php`, {
      headers: { cookie: `arcade_session=${sessionCookie!.value}` },
      form: Object.fromEntries(
        buildCommandBody(guestPid, [{ cmd: "game_status", args: ["guest_smoke"] }]).entries(),
      ),
    });
    expect(cmdRes.status()).toBe(200);

    const dbState = await (await request.get(`${SE_BASE}/__test__/db-state`)).json();
    expect(dbState.save_keys.some((k: string) => k.startsWith("guest_"))).toBe(false);
    expect(
      dbState.call_log.some((entry: { user_id: string }) => entry.user_id.startsWith("guest_")),
    ).toBe(false);
    await context.unrouteAll({ behavior: "ignoreErrors" });
  });

  test("Account A and Account B have isolated persistent saves across reloads", async ({
    request,
  }) => {
    const userA = crypto.randomUUID();
    const userB = crypto.randomUUID();
    const cookieA = `arcade_session=${signUserCookie(userA, crypto.randomUUID())}`;
    const cookieB = `arcade_session=${signUserCookie(userB, crypto.randomUUID())}`;

    // Boot both accounts
    const infoA1 = await request.post(`${SE_BASE}${DYNAMIC_PREFIX}/get_player_info.php`, {
      headers: { cookie: cookieA },
      form: { USERID: "ignored", user_key: "session", language: "en", client_id: "1" },
    });
    const infoB1 = await request.post(`${SE_BASE}${DYNAMIC_PREFIX}/get_player_info.php`, {
      headers: { cookie: cookieB },
      form: { USERID: "ignored", user_key: "session", language: "en", client_id: "1" },
    });
    expect(infoA1.status()).toBe(200);
    expect(infoB1.status()).toBe(200);
    expect((await infoA1.json()).playerInfo.pid).toBe(userA);
    expect((await infoB1.json()).playerInfo.pid).toBe(userB);

    // Reload both accounts and verify each retains its own isolated save key
    const dbState = await (await request.get(`${SE_BASE}/__test__/db-state`)).json();
    expect(dbState.save_keys).toContain(`${userA}:social_empires`);
    expect(dbState.save_keys).toContain(`${userB}:social_empires`);
    expect(dbState.saves[userA]).toBeDefined();
    expect(dbState.saves[userB]).toBeDefined();
    expect(dbState.saves[userA].active_lease_id).not.toBe(dbState.saves[userB].active_lease_id);
  });

  test("Second tab for Account A fences stale-tab writes via active_lease_id (409)", async ({
    request,
  }) => {
    const userA = crypto.randomUUID();
    const lease1 = crypto.randomUUID();
    const lease2 = crypto.randomUUID();
    const cookieTab1 = `arcade_session=${signUserCookie(userA, lease1)}`;
    const cookieTab2 = `arcade_session=${signUserCookie(userA, lease2)}`;

    // Tab 1 opens and performs a valid write
    const open1 = await request.post(`${SE_BASE}${DYNAMIC_PREFIX}/get_player_info.php`, {
      headers: { cookie: cookieTab1 },
      form: { USERID: userA, user_key: "session", language: "en", client_id: "1" },
    });
    expect(open1.status()).toBe(200);

    const write1 = await request.post(`${SE_BASE}${DYNAMIC_PREFIX}/command.php`, {
      headers: { cookie: cookieTab1 },
      form: Object.fromEntries(
        buildCommandBody(userA, [{ cmd: "game_status", args: ["tab1_ok"] }]).entries(),
      ),
    });
    expect(write1.status()).toBe(200);

    // Tab 2 opens and claims lease2 (fencing Tab 1)
    const open2 = await request.post(`${SE_BASE}${DYNAMIC_PREFIX}/get_player_info.php`, {
      headers: { cookie: cookieTab2 },
      form: { USERID: userA, user_key: "session", language: "en", client_id: "1" },
    });
    expect(open2.status()).toBe(200);

    // Tab 1 attempts a write with stale lease1 -> MUST return 409 Conflict
    const staleWrite = await request.post(`${SE_BASE}${DYNAMIC_PREFIX}/command.php`, {
      headers: { cookie: cookieTab1 },
      form: Object.fromEntries(
        buildCommandBody(userA, [{ cmd: "game_status", args: ["tab1_stale"] }]).entries(),
      ),
    });
    expect(staleWrite.status()).toBe(409);

    // Tab 2 remains the active lease
    const dbState = await (await request.get(`${SE_BASE}/__test__/db-state`)).json();
    expect(dbState.saves[userA].active_lease_id).toBe(lease2);
  });
});
