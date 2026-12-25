import crypto from "node:crypto";
import type { SupabaseClient } from "@supabase/supabase-js";
import { getGameBySlug } from "@/lib/catalog";
import type { AccountBackupEntry, AccountGameSaveEntry } from "@/lib/saves-format";

export { formatUtcTimestamp, type AccountBackupEntry, type AccountGameSaveEntry } from "@/lib/saves-format";

const VALID_SLUG_REGEX = /^[a-z0-9][a-z0-9_-]{0,63}$/;
const UUID_REGEX =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export interface StoredSaveRow {
  user_id: string;
  game_slug: string;
  save_data: Record<string, unknown>;
  active_lease_id: string | null;
  updated_at: string;
}

export interface StoredBackupRow {
  id: number;
  user_id: string;
  game_slug: string;
  save_data: Record<string, unknown>;
  created_at: string;
}

export interface SaveSummaryRow {
  game_slug: string;
  updated_at: string;
}

export interface BackupSummaryRow {
  id: number;
  game_slug: string;
  created_at: string;
}

export interface SaveRestoreRepository {
  getBackup(userId: string, gameSlug: string, backupId: number): Promise<StoredBackupRow | null>;
  getCurrentSave(userId: string, gameSlug: string): Promise<StoredSaveRow | null>;
  insertBackup(
    userId: string,
    gameSlug: string,
    saveData: Record<string, unknown>,
    createdAt: string,
  ): Promise<StoredBackupRow>;
  overwriteSave(
    userId: string,
    gameSlug: string,
    saveData: Record<string, unknown>,
    newLeaseId: string,
    updatedAt: string,
  ): Promise<StoredSaveRow>;
}

export interface SaveRestoreDeps {
  authenticatedUserId: string | null;
  repo: SaveRestoreRepository;
  now?: () => Date;
  generateLeaseId?: () => string;
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function jsonResponse(body: Record<string, unknown>, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "content-type": "application/json",
      "cache-control": "no-store",
    },
  });
}

function isSameOrigin(request: Request): boolean {
  const originHeader = request.headers.get("origin");
  if (!originHeader) return true;

  let originHost: string;
  try {
    originHost = new URL(originHeader).host;
  } catch {
    return false;
  }

  const forwardedHost = request.headers.get("x-forwarded-host")?.split(",")[0]?.trim();
  const hostHeader = request.headers.get("host")?.trim();
  let requestHost: string;
  try {
    requestHost = forwardedHost || hostHeader || new URL(request.url).host;
  } catch {
    return false;
  }

  return originHost === requestHost;
}

export async function handleSaveRestore(
  request: Request,
  slug: string,
  deps: SaveRestoreDeps,
): Promise<Response> {
  const userId = deps.authenticatedUserId;
  if (!userId || !UUID_REGEX.test(userId)) {
    return jsonResponse({ error: "Authentication required" }, 401);
  }

  if (!isSameOrigin(request)) {
    return jsonResponse({ error: "Cross-origin restore request rejected" }, 403);
  }

  if (!VALID_SLUG_REGEX.test(slug)) {
    return jsonResponse({ error: "Invalid game slug" }, 400);
  }

  if (!getGameBySlug(slug)) {
    return jsonResponse({ error: "Game not found" }, 404);
  }

  let body: Record<string, unknown>;
  try {
    const raw = await request.text();
    if (!raw.trim()) {
      return jsonResponse({ error: "Missing JSON body" }, 400);
    }
    const parsed: unknown = JSON.parse(raw);
    if (!isPlainObject(parsed)) {
      return jsonResponse({ error: "Request body must be a JSON object" }, 400);
    }
    body = parsed;
  } catch {
    return jsonResponse({ error: "Invalid JSON body" }, 400);
  }

  const backupId = body.backupId;
  if (typeof backupId !== "number" || !Number.isSafeInteger(backupId) || backupId <= 0) {
    return jsonResponse({ error: "backupId must be a positive integer" }, 400);
  }

  let targetBackup: StoredBackupRow | null;
  try {
    targetBackup = await deps.repo.getBackup(userId, slug, backupId);
  } catch {
    return jsonResponse({ error: "Failed to load backup record" }, 500);
  }

  if (!targetBackup) {
    return jsonResponse({ error: "Backup not found" }, 404);
  }

  if (!isPlainObject(targetBackup.save_data)) {
    return jsonResponse({ error: "Backup payload is corrupted" }, 500);
  }

  let currentSave: StoredSaveRow | null;
  try {
    currentSave = await deps.repo.getCurrentSave(userId, slug);
  } catch {
    return jsonResponse({ error: "Failed to inspect current cloud save" }, 500);
  }

  const timestamp = (deps.now ? deps.now() : new Date()).toISOString();

  // Safety backup MUST succeed strictly before overwriting `public.game_saves`.
  let safetyBackup: StoredBackupRow | null = null;
  if (currentSave && isPlainObject(currentSave.save_data)) {
    try {
      safetyBackup = await deps.repo.insertBackup(userId, slug, currentSave.save_data, timestamp);
    } catch {
      return jsonResponse(
        { error: "Failed to create safety backup before restore; current save was kept intact" },
        500,
      );
    }
  }

  // Replace `active_lease_id` with a fresh unheld UUID (never NULL) so stale open tabs are fenced.
  const nextLeaseId = deps.generateLeaseId ? deps.generateLeaseId() : crypto.randomUUID();

  let updatedSave: StoredSaveRow;
  try {
    updatedSave = await deps.repo.overwriteSave(
      userId,
      slug,
      targetBackup.save_data,
      nextLeaseId,
      timestamp,
    );
  } catch {
    return jsonResponse({ error: "Failed to restore cloud save" }, 500);
  }

  return jsonResponse(
    {
      ok: true,
      gameSlug: slug,
      restoredBackupId: targetBackup.id,
      updatedAt: updatedSave.updated_at,
      safetyBackup: safetyBackup
        ? {
            id: safetyBackup.id,
            gameSlug: safetyBackup.game_slug,
            createdAt: safetyBackup.created_at,
          }
        : null,
    },
    200,
  );
}

export function createSupabaseSaveRestoreRepo(admin: SupabaseClient): SaveRestoreRepository {
  return {
    async getBackup(userId, gameSlug, backupId) {
      const { data, error } = await admin
        .from("game_save_backups")
        .select("id, user_id, game_slug, save_data, created_at")
        .eq("id", backupId)
        .eq("user_id", userId)
        .eq("game_slug", gameSlug)
        .maybeSingle();

      if (error) {
        throw new Error(error.message);
      }
      if (!data) return null;
      return {
        id: Number(data.id),
        user_id: String(data.user_id),
        game_slug: String(data.game_slug),
        save_data: data.save_data as Record<string, unknown>,
        created_at: String(data.created_at),
      };
    },

    async getCurrentSave(userId, gameSlug) {
      const { data, error } = await admin
        .from("game_saves")
        .select("user_id, game_slug, save_data, active_lease_id, updated_at")
        .eq("user_id", userId)
        .eq("game_slug", gameSlug)
        .maybeSingle();

      if (error) {
        throw new Error(error.message);
      }
      if (!data) return null;
      return {
        user_id: String(data.user_id),
        game_slug: String(data.game_slug),
        save_data: data.save_data as Record<string, unknown>,
        active_lease_id: data.active_lease_id ? String(data.active_lease_id) : null,
        updated_at: String(data.updated_at),
      };
    },

    async insertBackup(userId, gameSlug, saveData, createdAt) {
      const { data, error } = await admin
        .from("game_save_backups")
        .insert({
          user_id: userId,
          game_slug: gameSlug,
          save_data: saveData,
          created_at: createdAt,
        })
        .select("id, user_id, game_slug, created_at")
        .single();

      if (error || !data) {
        throw new Error(error?.message ?? "Backup insert returned no row");
      }
      return {
        id: Number(data.id),
        user_id: String(data.user_id),
        game_slug: String(data.game_slug),
        save_data: saveData,
        created_at: String(data.created_at),
      };
    },

    async overwriteSave(userId, gameSlug, saveData, newLeaseId, updatedAt) {
      const { data, error } = await admin
        .from("game_saves")
        .upsert(
          {
            user_id: userId,
            game_slug: gameSlug,
            save_data: saveData,
            active_lease_id: newLeaseId,
            updated_at: updatedAt,
          },
          { onConflict: "user_id,game_slug" },
        )
        .select("user_id, game_slug, active_lease_id, updated_at")
        .single();

      if (error || !data) {
        throw new Error(error?.message ?? "Save upsert returned no row");
      }
      return {
        user_id: String(data.user_id),
        game_slug: String(data.game_slug),
        save_data: saveData,
        active_lease_id: data.active_lease_id ? String(data.active_lease_id) : null,
        updated_at: String(data.updated_at),
      };
    },
  };
}

export function buildAccountDashboardData(
  saves: readonly SaveSummaryRow[],
  backups: readonly BackupSummaryRow[],
): AccountGameSaveEntry[] {
  const savesBySlug = new Map<string, string>();
  for (const row of saves) {
    savesBySlug.set(row.game_slug, row.updated_at);
  }

  const backupsBySlug = new Map<string, AccountBackupEntry[]>();
  for (const row of backups) {
    const list = backupsBySlug.get(row.game_slug) ?? [];
    list.push({ id: Number(row.id), createdAt: row.created_at });
    backupsBySlug.set(row.game_slug, list);
  }

  const slugs = new Set<string>([...savesBySlug.keys(), ...backupsBySlug.keys()]);
  const entries: AccountGameSaveEntry[] = [];

  for (const slug of slugs) {
    const game = getGameBySlug(slug);
    if (!game) continue;
    const gameBackups = [...(backupsBySlug.get(slug) ?? [])].sort((a, b) => {
      const diff = Date.parse(b.createdAt) - Date.parse(a.createdAt);
      return diff !== 0 ? diff : b.id - a.id;
    });
    entries.push({
      slug: game.slug,
      title: game.title,
      cover: game.cover,
      coverAlt: game.coverAlt,
      status: game.status,
      statusLabel: game.statusLabel,
      lastPlayedAt: savesBySlug.get(slug) ?? null,
      backups: gameBackups,
    });
  }

  return entries.sort((a, b) => {
    const aTime = a.lastPlayedAt ? Date.parse(a.lastPlayedAt) : -Infinity;
    const bTime = b.lastPlayedAt ? Date.parse(b.lastPlayedAt) : -Infinity;
    if (bTime !== aTime) return bTime - aTime;
    return a.title.localeCompare(b.title);
  });
}
