import { describe, expect, it } from "vitest";
import {
  buildAccountDashboardData,
  handleSaveRestore,
  type SaveRestoreRepository,
  type StoredBackupRow,
  type StoredSaveRow,
} from "@/lib/saves";

const USER_A = "11111111-1111-1111-1111-111111111111";
const USER_B = "22222222-2222-2222-2222-222222222222";
const STALE_LEASE = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa";

interface OpEntry {
  op: "insert_backup" | "upsert_save";
  slug: string;
  saveData: Record<string, unknown>;
  activeLeaseId?: string | null;
}

function createFakeRepo(options: {
  initialSave?: StoredSaveRow | null;
  backups?: StoredBackupRow[];
  failBackupInsert?: boolean;
  failSaveWrite?: boolean;
} = {}): {
  repo: SaveRestoreRepository;
  ops: OpEntry[];
  getCurrentSave: () => StoredSaveRow | null;
  getBackups: () => StoredBackupRow[];
} {
  let currentSave: StoredSaveRow | null = options.initialSave ?? null;
  const backups: StoredBackupRow[] = [...(options.backups ?? [])];
  const ops: OpEntry[] = [];
  let nextBackupId = Math.max(100, ...backups.map((b) => b.id)) + 1;

  const repo: SaveRestoreRepository = {
    async getBackup(userId, gameSlug, backupId) {
      return (
        backups.find(
          (row) => row.id === backupId && row.user_id === userId && row.game_slug === gameSlug,
        ) ?? null
      );
    },
    async getCurrentSave(userId, gameSlug) {
      if (currentSave && currentSave.user_id === userId && currentSave.game_slug === gameSlug) {
        return currentSave;
      }
      return null;
    },
    async insertBackup(userId, gameSlug, saveData, createdAt) {
      if (options.failBackupInsert) {
        throw new Error("Backup insert failed");
      }
      const created: StoredBackupRow = {
        id: nextBackupId++,
        user_id: userId,
        game_slug: gameSlug,
        save_data: structuredClone(saveData),
        created_at: createdAt,
      };
      backups.unshift(created);
      ops.push({
        op: "insert_backup",
        slug: gameSlug,
        saveData: structuredClone(saveData),
      });
      return created;
    },
    async overwriteSave(userId, gameSlug, saveData, newLeaseId, updatedAt) {
      if (options.failSaveWrite) {
        throw new Error("Save write failed");
      }
      currentSave = {
        user_id: userId,
        game_slug: gameSlug,
        save_data: structuredClone(saveData),
        active_lease_id: newLeaseId,
        updated_at: updatedAt,
      };
      ops.push({
        op: "upsert_save",
        slug: gameSlug,
        saveData: structuredClone(saveData),
        activeLeaseId: newLeaseId,
      });
      return currentSave;
    },
  };

  return {
    repo,
    ops,
    getCurrentSave: () => currentSave,
    getBackups: () => backups,
  };
}

function makeRestoreRequest(
  slug: string,
  body: Record<string, unknown>,
  extraHeaders: Record<string, string> = {},
): Request {
  return new Request(`https://arcade.local/api/saves/${slug}/restore`, {
    method: "POST",
    headers: {
      "content-type": "application/json",
      origin: "https://arcade.local",
      ...extraHeaders,
    },
    body: JSON.stringify(body),
  });
}

describe("POST /api/saves/[slug]/restore handler", () => {
  it("rejects unauthenticated requests with 401 and performs zero writes", async () => {
    const fake = createFakeRepo();
    const res = await handleSaveRestore(
      makeRestoreRequest("social_empires", { backupId: 1 }),
      "social_empires",
      { authenticatedUserId: null, repo: fake.repo },
    );

    expect(res.status).toBe(401);
    expect(fake.ops).toHaveLength(0);
  });

  it("rejects guest or malformed user IDs with 401", async () => {
    const fake = createFakeRepo();
    const res = await handleSaveRestore(
      makeRestoreRequest("social_empires", { backupId: 1 }),
      "social_empires",
      { authenticatedUserId: "guest_0123456789abcdef01234567", repo: fake.repo },
    );

    expect(res.status).toBe(401);
    expect(fake.ops).toHaveLength(0);
  });

  it("rejects invalid and unknown game slugs", async () => {
    const fake = createFakeRepo();
    const invalidRes = await handleSaveRestore(
      makeRestoreRequest("bad", { backupId: 1 }),
      "../admin",
      { authenticatedUserId: USER_A, repo: fake.repo },
    );
    expect(invalidRes.status).toBe(400);

    const unknownRes = await handleSaveRestore(
      makeRestoreRequest("unknown_game", { backupId: 1 }),
      "unknown_game",
      { authenticatedUserId: USER_A, repo: fake.repo },
    );
    expect(unknownRes.status).toBe(404);
    expect(fake.ops).toHaveLength(0);
  });

  it("rejects invalid backupId payloads with 400", async () => {
    const fake = createFakeRepo();
    for (const badId of [0, -5, "1", 1.5, null, undefined]) {
      const res = await handleSaveRestore(
        makeRestoreRequest("social_empires", { backupId: badId }),
        "social_empires",
        { authenticatedUserId: USER_A, repo: fake.repo },
      );
      expect(res.status).toBe(400);
    }
    expect(fake.ops).toHaveLength(0);
  });

  it("rejects cross-origin restore requests with 403", async () => {
    const fake = createFakeRepo();
    const res = await handleSaveRestore(
      makeRestoreRequest(
        "social_empires",
        { backupId: 42 },
        { origin: "https://evil.example" },
      ),
      "social_empires",
      { authenticatedUserId: USER_A, repo: fake.repo },
    );

    expect(res.status).toBe(403);
    expect(fake.ops).toHaveLength(0);
  });

  it("returns 404 when backup does not exist or belongs to another user", async () => {
    const fake = createFakeRepo({
      backups: [
        {
          id: 77,
          user_id: USER_B,
          game_slug: "social_empires",
          save_data: { food: 999 },
          created_at: "2026-12-25T10:00:00.000Z",
        },
      ],
    });

    const res = await handleSaveRestore(
      makeRestoreRequest("social_empires", { backupId: 77, user_id: USER_B }),
      "social_empires",
      { authenticatedUserId: USER_A, repo: fake.repo },
    );

    expect(res.status).toBe(404);
    expect(fake.ops).toHaveLength(0);
  });

  it("creates a safety backup BEFORE overwriting game_saves and replaces stale active_lease_id with a fresh UUID", async () => {
    const fake = createFakeRepo({
      initialSave: {
        user_id: USER_A,
        game_slug: "social_empires",
        save_data: { food: 1200, level: 9 },
        active_lease_id: STALE_LEASE,
        updated_at: "2026-12-25T12:00:00.000Z",
      },
      backups: [
        {
          id: 12,
          user_id: USER_A,
          game_slug: "social_empires",
          save_data: { food: 500, level: 4 },
          created_at: "2026-12-25T09:00:00.000Z",
        },
      ],
    });

    const res = await handleSaveRestore(
      makeRestoreRequest("social_empires", {
        backupId: 12,
        user_id: USER_B,
        save_data: { food: 999999 },
      }),
      "social_empires",
      { authenticatedUserId: USER_A, repo: fake.repo },
    );

    expect(res.status).toBe(200);
    expect(res.headers.get("cache-control")).toBe("no-store");

    // Strictly ordered: safety backup insert BEFORE game_saves overwrite.
    expect(fake.ops).toHaveLength(2);
    expect(fake.ops[0].op).toBe("insert_backup");
    expect(fake.ops[0].saveData).toEqual({ food: 1200, level: 9 });
    expect(fake.ops[1].op).toBe("upsert_save");
    expect(fake.ops[1].saveData).toEqual({ food: 500, level: 4 });

    // Stale lease MUST be replaced with a new non-null UUID (null allows stale writes in store.py).
    const updated = fake.getCurrentSave();
    expect(updated).not.toBeNull();
    expect(updated?.active_lease_id).not.toBeNull();
    expect(updated?.active_lease_id).not.toBe(STALE_LEASE);
    expect(updated?.active_lease_id).toMatch(
      /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i,
    );
    expect(updated?.save_data).toEqual({ food: 500, level: 4 });

    const body = (await res.json()) as Record<string, unknown>;
    expect(body.ok).toBe(true);
    expect(body.gameSlug).toBe("social_empires");
    expect(body.restoredBackupId).toBe(12);
    expect(body.safetyBackup).toMatchObject({
      gameSlug: "social_empires",
    });
    expect(JSON.stringify(body)).not.toContain("999999");
    expect(JSON.stringify(body)).not.toContain("\"food\":500");
  });

  it("aborts overwrite if safety backup creation fails", async () => {
    const fake = createFakeRepo({
      initialSave: {
        user_id: USER_A,
        game_slug: "social_empires",
        save_data: { food: 1200 },
        active_lease_id: STALE_LEASE,
        updated_at: "2026-12-25T12:00:00.000Z",
      },
      backups: [
        {
          id: 12,
          user_id: USER_A,
          game_slug: "social_empires",
          save_data: { food: 500 },
          created_at: "2026-12-25T09:00:00.000Z",
        },
      ],
      failBackupInsert: true,
    });

    const res = await handleSaveRestore(
      makeRestoreRequest("social_empires", { backupId: 12 }),
      "social_empires",
      { authenticatedUserId: USER_A, repo: fake.repo },
    );

    expect(res.status).toBe(500);
    expect(fake.ops).toHaveLength(0);
    expect(fake.getCurrentSave()?.save_data).toEqual({ food: 1200 });
    expect(fake.getCurrentSave()?.active_lease_id).toBe(STALE_LEASE);
  });

  it("restores backup directly when no current save row exists", async () => {
    const fake = createFakeRepo({
      initialSave: null,
      backups: [
        {
          id: 5,
          user_id: USER_A,
          game_slug: "social_wars",
          save_data: { oil: 300, steel: 150 },
          created_at: "2026-12-25T08:00:00.000Z",
        },
      ],
    });

    const res = await handleSaveRestore(
      makeRestoreRequest("social_wars", { backupId: 5 }),
      "social_wars",
      { authenticatedUserId: USER_A, repo: fake.repo },
    );

    expect(res.status).toBe(200);
    expect(fake.ops).toHaveLength(1);
    expect(fake.ops[0].op).toBe("upsert_save");
    expect(fake.getCurrentSave()?.save_data).toEqual({ oil: 300, steel: 150 });
    const body = (await res.json()) as Record<string, unknown>;
    expect(body.safetyBackup).toBeNull();
  });
});

describe("buildAccountDashboardData", () => {
  it("groups saves and backups by game, orders most recent first, and strips raw save payloads", () => {
    const result = buildAccountDashboardData(
      [
        {
          game_slug: "social_wars",
          updated_at: "2026-12-24T10:00:00.000Z",
        },
        {
          game_slug: "social_empires",
          updated_at: "2026-12-25T11:30:00.000Z",
        },
      ],
      [
        {
          id: 2,
          game_slug: "social_empires",
          created_at: "2026-12-25T09:00:00.000Z",
        },
        {
          id: 3,
          game_slug: "social_empires",
          created_at: "2026-12-25T11:00:00.000Z",
        },
      ],
    );

    expect(result.map((entry) => entry.slug)).toEqual(["social_empires", "social_wars"]);
    expect(result[0].title).toBe("Social Empires");
    expect(result[0].lastPlayedAt).toBe("2026-12-25T11:30:00.000Z");
    expect(result[0].backups.map((b) => b.id)).toEqual([3, 2]);
    expect(result[1].title).toBe("Social Wars");
    expect(result[1].backups).toEqual([]);
    expect(JSON.stringify(result)).not.toContain("save_data");
  });
});
