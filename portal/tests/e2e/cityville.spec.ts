import crypto from "node:crypto";
import { spawn, type ChildProcess } from "node:child_process";
import path from "node:path";
import { expect, test, type APIRequestContext } from "@playwright/test";

const SECRET_HEX = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
const CV_PORT = 5061;
const CV_BASE = `http://127.0.0.1:${CV_PORT}`;
const GATEWAY_PATH = "/flashservices/gateway.php";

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

async function waitForHealth(request: APIRequestContext, url: string, timeoutMs = 30_000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const res = await request.get(url);
      if (res.ok()) return;
    } catch {
      // retry until ready
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error(`Timed out waiting for ${url}`);
}

test.describe("2010s Arcade — Slice 4A CityVille (.NET 10) E2E", () => {
  test.describe.configure({ mode: "serial" });
  let cvProcess: ChildProcess | null = null;

  test.beforeAll(async ({ request }) => {
    const repoRoot = path.resolve(process.cwd(), "..");
    const projectPath = path.join(repoRoot, "games", "cityville", "CityVille.Arcade.Host");
    cvProcess = spawn(
      "dotnet",
      ["run", "--project", projectPath, "--no-launch-profile", "--no-build"],
      {
        env: {
          ...process.env,
          APP_SECRET_KEY: SECRET_HEX,
          HOST: "127.0.0.1",
          PORT: String(CV_PORT),
          ASPNETCORE_URLS: CV_BASE,
          CITYVILLE_ENABLE_TEST_ENDPOINT: "1",
        },
        stdio: "ignore",
      },
    );
    await waitForHealth(request, `${CV_BASE}/healthz`);
  });

  test.afterAll(() => {
    cvProcess?.kill();
    cvProcess = null;
  });

  test("CityVille backend guest launch normalizes Ruffle #22965 list and writes zero DB rows while portal hides /game/cityville", async ({
    page,
    request,
  }) => {
    await page.goto("/game/cityville");
    await expect(page.getByRole("heading", { name: "Game not found" })).toBeVisible();

    const launchRes = await request.post("/api/games/cityville/launch", {
      headers: { "content-type": "application/json" },
      data: { mode: "guest" },
    });
    expect(launchRes.status()).toBe(200);
    const launchJson = await launchRes.json();
    expect(launchJson.mode).toBe("guest");
    expect(launchJson.launchUrl).toBe("/games/cityville/");

    const setCookieHeader = launchRes.headers()["set-cookie"] ?? "";
    const sessionMatch = setCookieHeader.match(/arcade_session=([^;]+)/);
    expect(sessionMatch).not.toBeNull();

    const gwRes = await request.post(`${CV_BASE}${GATEWAY_PATH}`, {
      headers: {
        cookie: `arcade_session=${sessionMatch![1]}`,
        "content-type": "application/json",
      },
      data: {
        action: "setSeenFlag",
        flag: "guest_cityville_flag",
        paramsList: { "0": { building: "bakery" } },
      },
    });
    expect(gwRes.status()).toBe(200);
    const gwJson = await gwRes.json();
    expect(Array.isArray(gwJson.normalizedParams)).toBe(true);
    expect(gwJson.normalizedParams[0].building).toBe("bakery");

    const dbState = await (await request.get(`${CV_BASE}/__test__/db-state`)).json();
    expect(dbState.userIds.some((id: string) => id.startsWith("guest_"))).toBe(false);
  });

  test("CityVille enforces active_lease_id 409 fencing and rejects raw user_id", async ({
    request,
  }) => {
    const rawAttempt = await request.post(`${CV_BASE}${GATEWAY_PATH}?user_id=${crypto.randomUUID()}`, {
      data: { action: "getCity" },
    });
    expect(rawAttempt.status()).toBe(401);

    const userA = crypto.randomUUID();
    const lease1 = crypto.randomUUID();
    const lease2 = crypto.randomUUID();
    const cookieTab1 = `arcade_session=${signUserCookie(userA, lease1)}`;
    const cookieTab2 = `arcade_session=${signUserCookie(userA, lease2)}`;

    const tab1 = await request.post(`${CV_BASE}${GATEWAY_PATH}`, {
      headers: { cookie: cookieTab1, "content-type": "application/json" },
      data: { action: "setSeenFlag", flag: "tab_one_cv_flag" },
    });
    expect(tab1.status()).toBe(200);

    const tab2 = await request.get(`${CV_BASE}/`, {
      headers: { cookie: cookieTab2 },
    });
    expect(tab2.status()).toBe(200);

    const stale = await request.post(`${CV_BASE}${GATEWAY_PATH}`, {
      headers: { cookie: cookieTab1, "content-type": "application/json" },
      data: { action: "setSeenFlag", flag: "stale_cv_flag" },
    });
    expect(stale.status()).toBe(409);

    const dbState = await (await request.get(`${CV_BASE}/__test__/db-state`)).json();
    expect(dbState.userIds).toContain(userA);
    expect(dbState.users[userA].seenFlags).toContain("tab_one_cv_flag");
    expect(dbState.users[userA].seenFlags).not.toContain("stale_cv_flag");
    expect(dbState.users[userA].activeLeaseId).toBe(lease2);
  });
});
