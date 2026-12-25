import crypto from "node:crypto";
import { spawn, type ChildProcess } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { expect, test, type APIRequestContext, type BrowserContext } from "@playwright/test";

const SECRET_HEX = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
const EA_PORT = 5059;
const EA_BASE = `http://127.0.0.1:${EA_PORT}`;
const GATEWAY_PATH = "/127.0.0.1flashservices/gateway.php";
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

function encodeAmf0String(value: string): Buffer {
  const strBuf = Buffer.from(value, "utf8");
  const lenBuf = Buffer.alloc(2);
  lenBuf.writeUInt16BE(strBuf.length, 0);
  return Buffer.concat([lenBuf, strBuf]);
}

function encodeAmf0Batch(calls: Array<{ fn: string; params: string[] }>): Buffer {
  const writeStrictArray = (items: Buffer[]): Buffer => {
    const header = Buffer.alloc(5);
    header[0] = 0x0a; // strict array
    header.writeUInt32BE(items.length, 1);
    return Buffer.concat([header, ...items]);
  };
  const writeAmfStringVal = (s: string): Buffer =>
    Buffer.concat([Buffer.from([0x02]), encodeAmf0String(s)]);
  const writeNumberVal = (n: number): Buffer => {
    const b = Buffer.alloc(9);
    b[0] = 0x00;
    b.writeDoubleBE(n, 1);
    return b;
  };
  const writeObj = (props: Array<[string, Buffer]>): Buffer =>
    Buffer.concat([
      Buffer.from([0x03]),
      ...props.flatMap(([k, v]) => [encodeAmf0String(k), v]),
      Buffer.from([0x00, 0x00, 0x09]),
    ]);

  const callObjects = calls.map((call, idx) =>
    writeObj([
      ["functionName", writeAmfStringVal(call.fn)],
      ["sequence", writeNumberVal(idx + 1)],
      ["params", writeStrictArray(call.params.map(writeAmfStringVal))],
    ]),
  );

  const body = writeStrictArray([writeNumberVal(0), writeStrictArray(callObjects)]);
  const header = Buffer.from([0x00, 0x00, 0x00, 0x00, 0x00, 0x01]);
  const target = encodeAmf0String("/1");
  const response = encodeAmf0String("null");
  const lenBuf = Buffer.alloc(4);
  lenBuf.writeUInt32BE(body.length, 0);
  return Buffer.concat([header, target, response, lenBuf, body]);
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
  await context.route("**/games/empires_and_allies/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (url.pathname.startsWith("/api/")) {
      await route.continue();
      return;
    }
    const upstreamPath = url.pathname.replace(/^\/games\/empires_and_allies/, "") || "/";
    const upstreamUrl = `${EA_BASE}${upstreamPath}${url.search}`;
    const response = await route.fetch({ url: upstreamUrl });
    await route.fulfill({ response });
  });
}

test.describe("2010s Arcade — Slice 3C Empires & Allies E2E", () => {
  let eaProcess: ChildProcess | null = null;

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
    const scriptPath = path.join(process.cwd(), "tests", "e2e", "ea_e2e_server.py");
    eaProcess = spawn(pythonExe, [scriptPath], {
      env: { ...process.env, APP_SECRET_KEY: SECRET_HEX, E2E_EA_PORT: String(EA_PORT) },
      stdio: "ignore",
    });
    await waitForHealth(request, `${EA_BASE}/healthz`);
  });

  test.afterAll(() => {
    eaProcess?.kill();
    eaProcess = null;
  });

  test("/game/empires_and_allies shows Playable now, launches /games/empires_and_allies/, and Guest writes zero DB rows", async ({
    page,
    context,
    request,
  }) => {
    await routeGameProxy(context);
    await page.goto("/game/empires_and_allies");

    await expect(page.getByRole("heading", { level: 1, name: "Empires & Allies" })).toBeVisible();
    await expect(page.getByText("Playable now").first()).toBeVisible();

    const playGuest = page.getByRole("button", { name: "Play as Guest" });
    await expect(playGuest).toBeVisible();
    await playGuest.click();

    await expect(page.getByTestId("guest-caution-banner")).toContainText(GUEST_BANNER_TEXT);
    const frame = page.locator("iframe[data-testid='game-frame']");
    await expect(frame).toHaveAttribute("src", "/games/empires_and_allies/");

    const cookies = await context.cookies();
    const sessionCookie = cookies.find((c) => c.name === "arcade_session");
    expect(sessionCookie).toBeDefined();

    const amfRes = await request.post(`${EA_BASE}${GATEWAY_PATH}`, {
      headers: {
        cookie: `arcade_session=${sessionCookie!.value}`,
        "content-type": "application/x-amf",
      },
      data: encodeAmf0Batch([
        { fn: "UserService.initUser", params: [] },
        { fn: "UserService.setWorldName", params: ["Guest Island"] },
      ]),
    });
    expect(amfRes.status()).toBe(200);
    expect(amfRes.headers()["content-type"]).toContain("application/x-amf");

    const dbState = await (await request.get(`${EA_BASE}/__test__/db-state`)).json();
    expect(dbState.save_keys.some((k: string) => k.startsWith("guest_"))).toBe(false);
    expect(
      dbState.call_log.some((entry: { user_id: string }) => entry.user_id.startsWith("guest_")),
    ).toBe(false);

    await context.unrouteAll({ behavior: "ignoreErrors" });
  });

  test("Empires & Allies enforces active_lease_id 409 fencing across tabs", async ({ request }) => {
    const userA = crypto.randomUUID();
    const lease1 = crypto.randomUUID();
    const lease2 = crypto.randomUUID();
    const cookieTab1 = `arcade_session=${signUserCookie(userA, lease1)}`;
    const cookieTab2 = `arcade_session=${signUserCookie(userA, lease2)}`;

    const open1 = await request.post(`${EA_BASE}${GATEWAY_PATH}`, {
      headers: { cookie: cookieTab1, "content-type": "application/x-amf" },
      data: encodeAmf0Batch([
        { fn: "UserService.initUser", params: [] },
        { fn: "UserService.setWorldName", params: ["Tab One Empire"] },
      ]),
    });
    expect(open1.status()).toBe(200);

    const open2 = await request.get(`${EA_BASE}/`, {
      headers: { cookie: cookieTab2 },
    });
    expect(open2.status()).toBe(200);

    const staleWrite = await request.post(`${EA_BASE}${GATEWAY_PATH}`, {
      headers: { cookie: cookieTab1, "content-type": "application/x-amf" },
      data: encodeAmf0Batch([{ fn: "UserService.setWorldName", params: ["Stale Overwrite"] }]),
    });
    expect(staleWrite.status()).toBe(409);

    const dbState = await (await request.get(`${EA_BASE}/__test__/db-state`)).json();
    expect(dbState.save_keys).toContain(`${userA}:empires_and_allies`);
    expect(dbState.saves[userA].worldName).toBe("Tab One Empire");
    expect(dbState.saves[userA].active_lease_id).toBe(lease2);
  });
});
