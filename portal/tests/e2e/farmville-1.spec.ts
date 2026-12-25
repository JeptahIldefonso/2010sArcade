import crypto from "node:crypto";
import { spawn, type ChildProcess } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { expect, test, type APIRequestContext, type BrowserContext } from "@playwright/test";

const SECRET_HEX = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
const FV_PORT = 5060;
const FV_BASE = `http://127.0.0.1:${FV_PORT}`;
const GATEWAY_PATH = "/flashservices/gateway.php";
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

function encodeFvAmf0Batch(
  calls: Array<{ fn: string; params: Array<string | number | boolean> }>,
): Buffer {
  const writeStrictArray = (items: Buffer[]): Buffer => {
    const header = Buffer.alloc(5);
    header[0] = 0x0a;
    header.writeUInt32BE(items.length, 1);
    return Buffer.concat([header, ...items]);
  };
  const writeStringVal = (s: string): Buffer =>
    Buffer.concat([Buffer.from([0x02]), encodeAmf0String(s)]);
  const writeNumberVal = (n: number): Buffer => {
    const b = Buffer.alloc(9);
    b[0] = 0x00;
    b.writeDoubleBE(n, 1);
    return b;
  };
  const writeBoolVal = (v: boolean): Buffer => Buffer.from([0x01, v ? 1 : 0]);
  const writeParam = (p: string | number | boolean): Buffer => {
    if (typeof p === "string") return writeStringVal(p);
    if (typeof p === "number") return writeNumberVal(p);
    return writeBoolVal(p);
  };
  const writeObj = (props: Array<[string, Buffer]>): Buffer =>
    Buffer.concat([
      Buffer.from([0x03]),
      ...props.flatMap(([k, v]) => [encodeAmf0String(k), v]),
      Buffer.from([0x00, 0x00, 0x09]),
    ]);

  const callObjects = calls.map((call, idx) =>
    writeObj([
      ["functionName", writeStringVal(call.fn)],
      ["sequence", writeNumberVal(idx + 1)],
      ["params", writeStrictArray(call.params.map(writeParam))],
    ]),
  );

  const authHeader = writeObj([["uid", writeStringVal("99999999")]]);
  const body = writeStrictArray([authHeader, writeStrictArray(callObjects)]);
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
  await context.route("**/games/farmville_1/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (url.pathname.startsWith("/api/")) {
      await route.continue();
      return;
    }
    const upstreamPath = url.pathname.replace(/^\/games\/farmville_1/, "") || "/";
    const upstreamUrl = `${FV_BASE}${upstreamPath}${url.search}`;
    const response = await route.fetch({ url: upstreamUrl });
    await route.fulfill({ response });
  });
}

test.describe("2010s Arcade — Slice 3D FarmVille 1 E2E", () => {
  let fvProcess: ChildProcess | null = null;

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
    const scriptPath = path.join(process.cwd(), "tests", "e2e", "fv_e2e_server.py");
    fvProcess = spawn(pythonExe, [scriptPath], {
      env: { ...process.env, APP_SECRET_KEY: SECRET_HEX, E2E_FV_PORT: String(FV_PORT) },
      stdio: "ignore",
    });
    await waitForHealth(request, `${FV_BASE}/healthz`);
  });

  test.afterAll(() => {
    fvProcess?.kill();
    fvProcess = null;
  });

  test("/game/farmville_1 shows Playable now, launches /games/farmville_1/, and Guest writes zero DB rows", async ({
    page,
    context,
    request,
  }) => {
    await routeGameProxy(context);
    await page.goto("/game/farmville_1");

    await expect(page.getByRole("heading", { level: 1, name: "FarmVille 1" })).toBeVisible();
    await expect(page.getByText("Playable now").first()).toBeVisible();

    const playGuest = page.getByRole("button", { name: "Play as Guest" });
    await expect(playGuest).toBeVisible();
    await playGuest.click();

    await expect(page.getByTestId("guest-caution-banner")).toContainText(GUEST_BANNER_TEXT);
    const frame = page.locator("iframe[data-testid='game-frame']");
    await expect(frame).toHaveAttribute("src", "/games/farmville_1/");

    const cookies = await context.cookies();
    const sessionCookie = cookies.find((c) => c.name === "arcade_session");
    expect(sessionCookie).toBeDefined();

    const amfRes = await request.post(`${FV_BASE}${GATEWAY_PATH}`, {
      headers: {
        cookie: `arcade_session=${sessionCookie!.value}`,
        "content-type": "application/x-amf",
      },
      data: encodeFvAmf0Batch([
        { fn: "UserService.initUser", params: ["Guest Farmer", 0, true, true] },
        { fn: "UserService.setSeenFlag", params: ["guest_e2e_flag"] },
      ]),
    });
    expect(amfRes.status()).toBe(200);
    expect(amfRes.headers()["content-type"]).toContain("application/x-amf");

    const dbState = await (await request.get(`${FV_BASE}/__test__/db-state`)).json();
    expect(dbState.save_keys.some((k: string) => k.startsWith("guest_"))).toBe(false);
    expect(
      dbState.call_log.some((entry: { user_id: string }) => entry.user_id.startsWith("guest_")),
    ).toBe(false);

    await context.unrouteAll({ behavior: "ignoreErrors" });
  });

  test("FarmVille 1 enforces active_lease_id 409 fencing across tabs", async ({ request }) => {
    const userA = crypto.randomUUID();
    const lease1 = crypto.randomUUID();
    const lease2 = crypto.randomUUID();
    const cookieTab1 = `arcade_session=${signUserCookie(userA, lease1)}`;
    const cookieTab2 = `arcade_session=${signUserCookie(userA, lease2)}`;

    const open1 = await request.post(`${FV_BASE}${GATEWAY_PATH}`, {
      headers: { cookie: cookieTab1, "content-type": "application/x-amf" },
      data: encodeFvAmf0Batch([
        { fn: "UserService.initUser", params: ["Tab One Farmer", 0, true, true] },
        { fn: "UserService.setSeenFlag", params: ["tab_one_flag"] },
      ]),
    });
    expect(open1.status()).toBe(200);

    const open2 = await request.get(`${FV_BASE}/`, {
      headers: { cookie: cookieTab2 },
    });
    expect(open2.status()).toBe(200);

    const staleWrite = await request.post(`${FV_BASE}${GATEWAY_PATH}`, {
      headers: { cookie: cookieTab1, "content-type": "application/x-amf" },
      data: encodeFvAmf0Batch([{ fn: "UserService.setSeenFlag", params: ["stale_overwrite"] }]),
    });
    expect(staleWrite.status()).toBe(409);

    const dbState = await (await request.get(`${FV_BASE}/__test__/db-state`)).json();
    expect(dbState.save_keys).toContain(`${userA}:farmville_1`);
    expect(dbState.saves[userA].seenFlags.tab_one_flag).toBe(true);
    expect(dbState.saves[userA].seenFlags.stale_overwrite).toBeUndefined();
    expect(dbState.saves[userA].active_lease_id).toBe(lease2);
  });
});
