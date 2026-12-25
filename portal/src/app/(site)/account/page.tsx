import type { Metadata } from "next";
import { AccountDashboard } from "@/components/AccountDashboard";
import {
  buildAccountDashboardData,
  type AccountGameSaveEntry,
  type BackupSummaryRow,
  type SaveSummaryRow,
} from "@/lib/saves";
import { createSupabaseServerClient } from "@/lib/supabase/server";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Account — 2010s Arcade",
  description:
    "View your 2010s Arcade cloud saves, Last Played timestamps, and restore previous backup checkpoints.",
};

export default async function AccountPage() {
  let userEmail: string | null = null;
  let legacyUid: number | null = null;
  let saves: AccountGameSaveEntry[] = [];
  let loadError: string | null = null;

  try {
    const supabase = await createSupabaseServerClient();
    if (supabase) {
      const {
        data: { user },
      } = await supabase.auth.getUser();

      if (user) {
        userEmail = user.email ?? null;

        const [profileRes, savesRes, backupsRes] = await Promise.all([
          supabase
            .from("user_profiles")
            .select("legacy_uid")
            .eq("user_id", user.id)
            .maybeSingle(),
          supabase
            .from("game_saves")
            .select("game_slug, updated_at")
            .eq("user_id", user.id)
            .order("updated_at", { ascending: false }),
          supabase
            .from("game_save_backups")
            .select("id, game_slug, created_at")
            .eq("user_id", user.id)
            .order("created_at", { ascending: false })
            .limit(100),
        ]);

        if (profileRes.data && profileRes.data.legacy_uid !== undefined) {
          legacyUid = Number(profileRes.data.legacy_uid);
        }

        if (savesRes.error || backupsRes.error) {
          loadError = "Unable to load your cloud saves right now. Please try again shortly.";
        } else {
          const saveRows: SaveSummaryRow[] = (savesRes.data ?? []).map((row) => ({
            game_slug: String(row.game_slug),
            updated_at: String(row.updated_at),
          }));
          const backupRows: BackupSummaryRow[] = (backupsRes.data ?? []).map((row) => ({
            id: Number(row.id),
            game_slug: String(row.game_slug),
            created_at: String(row.created_at),
          }));
          saves = buildAccountDashboardData(saveRows, backupRows);
        }
      }
    }
  } catch {
    loadError = "Unable to verify your cloud save session right now.";
  }

  return (
    <div className="page-shell">
      <div className="container">
        <header className="page-header">
          <p className="page-kicker">Cloud ledger</p>
          <h1 className="page-title">Account</h1>
          <p className="page-lead">
            Review your saved games, check Last Played timestamps, and restore earlier backup
            checkpoints with automatic safety snapshots.
          </p>
        </header>

        <AccountDashboard
          initialUserEmail={userEmail}
          initialLegacyUid={legacyUid}
          initialSaves={saves}
          loadError={loadError}
        />
      </div>
    </div>
  );
}
