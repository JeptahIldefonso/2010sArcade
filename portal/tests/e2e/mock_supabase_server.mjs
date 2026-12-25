import http from "node:http";

const SERVICE_KEY = process.env.MOCK_SUPABASE_SERVICE_KEY ?? "test-service-role-key";
const ANON_KEY = process.env.MOCK_SUPABASE_ANON_KEY ?? "test-anon-key";
const ACCESS_TOKEN = process.env.MOCK_ACCESS_TOKEN ?? "mock-valid-access-token";
const USER_ID = "11111111-1111-1111-1111-111111111111";
const USER_EMAIL = "player@example.com";
const STALE_LEASE = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa";
const OTHER_USER_ID = "22222222-2222-2222-2222-222222222222";

const state = {
  profiles: [
    { user_id: USER_ID, legacy_uid: 10000042 },
    { user_id: OTHER_USER_ID, legacy_uid: 10000099 },
  ],
  saves: [
    {
      user_id: USER_ID,
      game_slug: "social_empires",
      save_data: { food: 1200, level: 9, secret_token: "do-not-expose" },
      active_lease_id: STALE_LEASE,
      updated_at: "2026-12-25T12:15:00.000Z",
    },
    {
      user_id: USER_ID,
      game_slug: "social_wars",
      save_data: { oil: 450, steel: 220 },
      active_lease_id: "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
      updated_at: "2026-12-24T18:30:00.000Z",
    },
    {
      user_id: OTHER_USER_ID,
      game_slug: "cityville",
      save_data: { gold: 5000 },
      active_lease_id: "cccccccc-cccc-cccc-cccc-cccccccccccc",
      updated_at: "2026-12-25T08:00:00.000Z",
    },
  ],
  backups: [
    {
      id: 102,
      user_id: USER_ID,
      game_slug: "social_empires",
      save_data: { food: 800, level: 6, secret_token: "backup-secret" },
      created_at: "2026-12-25T11:00:00.000Z",
    },
    {
      id: 101,
      user_id: USER_ID,
      game_slug: "social_empires",
      save_data: { food: 500, level: 4 },
      created_at: "2026-12-25T09:00:00.000Z",
    },
    {
      id: 201,
      user_id: OTHER_USER_ID,
      game_slug: "social_empires",
      save_data: { food: 99999 },
      created_at: "2026-12-25T10:00:00.000Z",
    },
  ],
  nextBackupId: 300,
  opLog: [],
};

function sendJson(res, status, payload, extraHeaders = {}) {
  res.writeHead(status, {
    "content-type": "application/json",
    "cache-control": "no-store",
    ...extraHeaders,
  });
  res.end(JSON.stringify(payload));
}

function readBody(req) {
  return new Promise((resolve, reject) => {
    let raw = "";
    req.on("data", (chunk) => {
      raw += chunk;
    });
    req.on("end", () => resolve(raw));
    req.on("error", reject);
  });
}

function isServiceAuthorized(req) {
  const apiKey = req.headers.apikey;
  const auth = req.headers.authorization;
  return apiKey === SERVICE_KEY || auth === `Bearer ${SERVICE_KEY}`;
}

function isUserAuthorized(req) {
  const auth = req.headers.authorization;
  return auth === `Bearer ${ACCESS_TOKEN}`;
}

function projectRow(row, selectParam) {
  if (!selectParam || selectParam === "*") return row;
  const cols = selectParam.split(",").map((c) => c.trim()).filter(Boolean);
  const out = {};
  for (const col of cols) {
    if (Object.prototype.hasOwnProperty.call(row, col)) {
      out[col] = row[col];
    }
  }
  return out;
}

function applyFilters(rows, searchParams) {
  let result = [...rows];
  for (const [key, value] of searchParams.entries()) {
    if (["select", "order", "limit", "offset", "on_conflict"].includes(key)) continue;
    if (value.startsWith("eq.")) {
      const target = value.slice(3);
      result = result.filter((row) => String(row[key]) === target);
    }
  }
  const order = searchParams.get("order");
  if (order) {
    const [col, dir] = order.split(".");
    const desc = dir === "desc";
    result.sort((a, b) => {
      const av = String(a[col] ?? "");
      const bv = String(b[col] ?? "");
      return desc ? bv.localeCompare(av) : av.localeCompare(bv);
    });
  }
  const limit = Number(searchParams.get("limit"));
  if (Number.isInteger(limit) && limit > 0) {
    result = result.slice(0, limit);
  }
  return result;
}

function respondRows(req, res, rows, status = 200) {
  const accept = String(req.headers.accept ?? "");
  if (accept.includes("application/vnd.pgrst.object+json")) {
    if (rows.length !== 1) {
      sendJson(res, 406, { code: "PGRST116", message: "Expected single row" });
      return;
    }
    sendJson(res, status, rows[0]);
    return;
  }
  sendJson(res, status, rows);
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url ?? "/", "http://127.0.0.1");
  const { pathname, searchParams } = url;

  if (pathname === "/healthz") {
    sendJson(res, 200, { ok: true });
    return;
  }

  if (pathname === "/__test__/db-state" && req.method === "GET") {
    sendJson(res, 200, {
      saves: state.saves,
      backups: state.backups,
      op_log: state.opLog,
    });
    return;
  }

  if (pathname === "/auth/v1/user" && req.method === "GET") {
    if (!isUserAuthorized(req)) {
      sendJson(res, 401, { message: "Invalid JWT" });
      return;
    }
    sendJson(res, 200, {
      id: USER_ID,
      aud: "authenticated",
      role: "authenticated",
      email: USER_EMAIL,
      app_metadata: { provider: "google", providers: ["google"] },
      user_metadata: { full_name: "Arcade Player" },
    });
    return;
  }

  const tableMatch = pathname.match(/^\/rest\/v1\/(user_profiles|game_saves|game_save_backups)$/);
  if (!tableMatch) {
    sendJson(res, 404, { error: `Unhandled route: ${req.method} ${pathname}` });
    return;
  }

  const table = tableMatch[1];

  if (req.method === "GET") {
    if (!isServiceAuthorized(req) && !isUserAuthorized(req)) {
      sendJson(res, 401, { message: "Unauthorized" });
      return;
    }

    let source =
      table === "user_profiles"
        ? state.profiles
        : table === "game_saves"
          ? state.saves
          : state.backups;

    // Enforce RLS for non-service requests.
    if (!isServiceAuthorized(req)) {
      source = source.filter((row) => row.user_id === USER_ID);
    }

    const filtered = applyFilters(source, searchParams).map((row) =>
      projectRow(row, searchParams.get("select")),
    );
    respondRows(req, res, filtered, 200);
    return;
  }

  // Only service-role key may write.
  if (!isServiceAuthorized(req)) {
    if (req.headers.apikey === ANON_KEY || isUserAuthorized(req)) {
      sendJson(res, 403, { code: "42501", message: "permission denied" });
      return;
    }
    sendJson(res, 401, { message: "Unauthorized" });
    return;
  }

  const rawBody = await readBody(req);
  const parsed = rawBody.trim() ? JSON.parse(rawBody) : {};

  if (table === "game_save_backups" && req.method === "POST") {
    const row = Array.isArray(parsed) ? parsed[0] : parsed;
    const inserted = {
      id: state.nextBackupId++,
      user_id: row.user_id,
      game_slug: row.game_slug,
      save_data: row.save_data,
      created_at: row.created_at ?? new Date().toISOString(),
    };
    state.backups.unshift(inserted);
    state.opLog.push({
      op: "insert_backup",
      table: "game_save_backups",
      id: inserted.id,
      user_id: inserted.user_id,
      game_slug: inserted.game_slug,
      save_data: inserted.save_data,
    });
    const projected = projectRow(inserted, searchParams.get("select"));
    respondRows(req, res, [projected], 201);
    return;
  }

  if (table === "game_saves" && (req.method === "POST" || req.method === "PATCH")) {
    const row = Array.isArray(parsed) ? parsed[0] : parsed;
    if (req.method === "PATCH") {
      const matches = applyFilters(state.saves, searchParams);
      const updated = [];
      for (const existing of matches) {
        Object.assign(existing, row);
        updated.push(existing);
        state.opLog.push({
          op: "update_save",
          table: "game_saves",
          user_id: existing.user_id,
          game_slug: existing.game_slug,
          save_data: existing.save_data,
          active_lease_id: existing.active_lease_id,
          updated_at: existing.updated_at,
        });
      }
      respondRows(
        req,
        res,
        updated.map((item) => projectRow(item, searchParams.get("select"))),
        200,
      );
      return;
    }

    const idx = state.saves.findIndex(
      (s) => s.user_id === row.user_id && s.game_slug === row.game_slug,
    );
    const nextRow = {
      user_id: row.user_id,
      game_slug: row.game_slug,
      save_data: row.save_data,
      active_lease_id: row.active_lease_id ?? null,
      updated_at: row.updated_at ?? new Date().toISOString(),
    };
    if (idx >= 0) {
      state.saves[idx] = nextRow;
    } else {
      state.saves.push(nextRow);
    }
    state.opLog.push({
      op: "upsert_save",
      table: "game_saves",
      user_id: nextRow.user_id,
      game_slug: nextRow.game_slug,
      save_data: nextRow.save_data,
      active_lease_id: nextRow.active_lease_id,
      updated_at: nextRow.updated_at,
    });
    respondRows(req, res, [projectRow(nextRow, searchParams.get("select"))], 201);
    return;
  }

  sendJson(res, 405, { message: "Method not allowed" });
});

const port = Number(process.env.MOCK_SUPABASE_PORT ?? 0);
server.listen(port, "127.0.0.1", () => {
  const addr = server.address();
  if (addr && typeof addr === "object") {
    console.log(`MOCK_SUPABASE_READY port=${addr.port}`);
  }
});
