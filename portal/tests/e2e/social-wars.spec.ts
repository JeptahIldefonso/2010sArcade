import crypto from "node:crypto";
import { spawn, type ChildProcess } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { expect, test, type APIRequestContext, type BrowserContext } from "@playwright/test";

const SECRET_HEX = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
const SW_PORT = 5057;
const SW_BASE = `http://127.0.0.1:${SW_PORT}`;
const DYNAMIC_PREFIX = "/dynamic/menvswomen/srvsexwars";
const GUEST_BANNER_TEXT =
  "Playing as Guest — progress will not be saved. Sign in with Google to save your progress to the cloud.";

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

function buildCommandBody(userId: string, commands: unknown[][]): URLSearchParams {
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
  await context.route("**/games/social_wars/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (url.pathname.startsWith("/api/")) {
      await route.continue();
      return;
    }
    const upstreamPath = url.pathname.replace(/^\/games\/social_wars/, "") || "/";
    const upstreamUrl = `${SW_BASE}${upstreamPath}${url.search}`;
    const response = await route.fetch({ url: upstreamUrl });
    await route.fulfill({ response });
  });
}

test.describe("2010s Arcade — Slice 3B Social Wars E2E", () => {
  let swProcess: ChildProcess | null = null;

  test.beforeAll(async ({ request }) => {
    const repoRoot = path.resolve(process.cwd(), "..");
    const venvDir = path.join(repoRoot, "packages", "cloud-save-py", ".venv");
    const venvPython =
      process.platform === "win32"
        ? path.join(venvDir, "Scripts", "python.exe")
        : path.join(venvDir, "bin", "python");
    const pythonExe =
      process.env.E2E_PYTHON ??
      (fs.existsSync(venvPython)
        ? venvPython
        : process.platform === "win32"
          ? "python"
          : "python3");
    const scriptPath = path.join(process.cwd(), "tests", "e2e", "sw_e2e_server.py");
    swProcess = spawn(pythonExe, [scriptPath], {
      env: { ...process.env, APP_SECRET_KEY: SECRET_HEX, E2E_SW_PORT: String(SW_PORT) },
      stdio: "ignore",
    });
    await waitForHealth(request, `${SW_BASE}/healthz`);
  });

  test.afterAll(() => {
    swProcess?.kill();
    swProcess = null;
  });

  test("/game/social_wars shows Playable now, launches /games/social_wars/, and Guest writes zero DB rows", async ({
    page,
    context,
    request,
  }) => {
    await routeGameProxy(context);
    await page.goto("/game/social_wars");

    await expect(page.getByRole("heading", { level: 1, name: "Social Wars" })).toBeVisible();
    await expect(page.getByText("Playable now").first()).toBeVisible();

    const playGuest = page.getByRole("button", { name: "Play as Guest" });
    await expect(playGuest).toBeVisible();
    await playGuest.click();

    await expect(page.getByTestId("guest-caution-banner")).toContainText(GUEST_BANNER_TEXT);
    const frame = page.locator("iframe[data-testid='game-frame']");
    await expect(frame).toHaveAttribute("src", "/games/social_wars/");

    const cookies = await context.cookies();
    const sessionCookie = cookies.find((c) => c.name === "arcade_session");
    expect(sessionCookie).toBeDefined();

    const infoRes = await request.post(`${SW_BASE}${DYNAMIC_PREFIX}/get_player_info.php`, {
      headers: { cookie: `arcade_session=${sessionCookie!.value}` },
      form: { USERID: "spoofed", user_key: "session", language: "en", client_id: "1" },
    });
    expect(infoRes.status()).toBe(200);
    const guestPid = (await infoRes.json()).playerInfo.pid as string;
    expect(guestPid).toMatch(/^guest_/);

    const cmdRes = await request.post(`${SW_BASE}${DYNAMIC_PREFIX}/command.php`, {
      headers: { cookie: `arcade_session=${sessionCookie!.value}` },
      form: Object.fromEntries(
        buildCommandBody(guestPid, [[0, "level_up", [2], [0, 5, 10, 0, 0, 0, 0, 0]]]).entries(),
      ),
    });
    expect(cmdRes.status()).toBe(200);

    const dbState = await (await request.get(`${SW_BASE}/__test__/db-state`)).json();
    expect(dbState.save_keys.some((k: string) => k.startsWith("guest_"))).toBe(false);
    expect(
      dbState.call_log.some((entry: { user_id: string }) => entry.user_id.startsWith("guest_")),
    ).toBe(false);

    await context.unrouteAll({ behavior: "ignoreErrors" });
  });

  test("Social Wars enforces active_lease_id 409 fencing across tabs", async ({ request }) => {
    const userA = crypto.randomUUID();
    const lease1 = crypto.randomUUID();
    const lease2 = crypto.randomUUID();
    const cookieTab1 = `arcade_session=${signUserCookie(userA, lease1)}`;
    const cookieTab2 = `arcade_session=${signUserCookie(userA, lease2)}`;

    const open1 = await request.post(`${SW_BASE}${DYNAMIC_PREFIX}/get_player_info.php`, {
      headers: { cookie: cookieTab1 },
      form: { USERID: userA, user_key: "session", language: "en", client_id: "1" },
    });
    expect(open1.status()).toBe(200);

    const write1 = await request.post(`${SW_BASE}${DYNAMIC_PREFIX}/command.php`, {
      headers: { cookie: cookieTab1 },
      form: Object.fromEntries(
        buildCommandBody(userA, [[0, "level_up", [3], [0, 10, 20, 0, 0, 0, 0, 0]]]).entries(),
      ),
    });
    expect(write1.status()).toBe(200);

    const open2 = await request.post(`${SW_BASE}${DYNAMIC_PREFIX}/get_player_info.php`, {
      headers: { cookie: cookieTab2 },
      form: { USERID: userA, user_key: "session", language: "en", client_id: "1" },
    });
    expect(open2.status()).toBe(200);

    const staleWrite = await request.post(`${SW_BASE}${DYNAMIC_PREFIX}/command.php`, {
      headers: { cookie: cookieTab1 },
      form: Object.fromEntries(
        buildCommandBody(userA, [[0, "level_up", [99], [0, 0, 0, 0, 0, 0, 0, 0]]]).entries(),
      ),
    });
    expect(staleWrite.status()).toBe(409);

    const dbState = await (await request.get(`${SW_BASE}/__test__/db-state`)).json();
    expect(dbState.save_keys).toContain(`${userA}:social_wars`);
    expect(dbState.saves[userA].level).toBe(3);
    expect(dbState.saves[userA].active_lease_id).toBe(lease2);
  });
});
