"use client";

import Link from "next/link";
import { useState } from "react";
import { formatUtcTimestamp, type AccountGameSaveEntry } from "@/lib/saves-format";
import { usePortal } from "@/components/portal-context";
import { ArrowUpRightIcon, CloudIcon, GoogleIcon } from "@/components/Icons";

interface AccountDashboardProps {
  initialUserEmail: string | null;
  initialLegacyUid: number | null;
  initialSaves: AccountGameSaveEntry[];
  loadError: string | null;
}

interface RestoreApiResponse {
  ok?: boolean;
  error?: string;
  gameSlug?: string;
  restoredBackupId?: number;
  updatedAt?: string;
  safetyBackup?: {
    id: number;
    gameSlug: string;
    createdAt: string;
  } | null;
}

export function AccountDashboard({
  initialUserEmail,
  initialLegacyUid,
  initialSaves,
  loadError,
}: AccountDashboardProps) {
  const { isLoggedIn, userEmail, busy, signInWithGoogle } = usePortal();
  const [saves, setSaves] = useState<AccountGameSaveEntry[]>(initialSaves);
  const [restoringKey, setRestoringKey] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(loadError);

  const effectiveEmail = userEmail ?? initialUserEmail;
  const totalCheckpoints = saves.reduce((sum, entry) => sum + entry.backups.length, 0);

  async function handleRestore(slug: string, title: string, backupId: number) {
    const key = `${slug}:${backupId}`;
    setRestoringKey(key);
    setFeedback(null);
    setError(null);

    try {
      const response = await fetch(`/api/saves/${encodeURIComponent(slug)}/restore`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ backupId }),
      });
      const payload = (await response.json()) as RestoreApiResponse;

      if (!response.ok || !payload.ok) {
        setError(payload.error ?? `Restore failed (${response.status})`);
        return;
      }

      setSaves((prev) => {
        const next = prev.map((entry) => {
          if (entry.slug !== slug) return entry;
          const nextBackups = payload.safetyBackup
            ? [
                {
                  id: payload.safetyBackup.id,
                  createdAt: payload.safetyBackup.createdAt,
                },
                ...entry.backups.filter((b) => b.id !== payload.safetyBackup!.id),
              ].sort((a, b) => {
                const diff = Date.parse(b.createdAt) - Date.parse(a.createdAt);
                return diff !== 0 ? diff : b.id - a.id;
              })
            : entry.backups;

          return {
            ...entry,
            lastPlayedAt: payload.updatedAt ?? entry.lastPlayedAt,
            backups: nextBackups,
          };
        });

        return next.sort((a, b) => {
          const aTime = a.lastPlayedAt ? Date.parse(a.lastPlayedAt) : -Infinity;
          const bTime = b.lastPlayedAt ? Date.parse(b.lastPlayedAt) : -Infinity;
          if (bTime !== aTime) return bTime - aTime;
          return a.title.localeCompare(b.title);
        });
      });

      const safetyNote = payload.safetyBackup
        ? ` A safety backup (#${payload.safetyBackup.id}) of your previous save was recorded first.`
        : "";
      setFeedback(
        `Restored ${title} to checkpoint #${backupId}.${safetyNote} Any other open tab for this game must be reloaded.`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to restore cloud save");
    } finally {
      setRestoringKey(null);
    }
  }

  if (!isLoggedIn) {
    return (
      <section className="account-signin-card" aria-labelledby="account-signin-heading">
        <div className="save-card-head">
          <span className="save-card-icon save-card-icon--cloud" aria-hidden="true">
            <CloudIcon size={18} />
          </span>
          <span className="plate-index" aria-hidden="true">
            01
          </span>
        </div>
        <h2 id="account-signin-heading" className="account-signin-title">
          Sign in to manage your cloud saves
        </h2>
        <p className="account-signin-copy">
          Guest sessions run strictly in memory and never write to the database. Sign in with your
          Google account to review your saved games, check Last Played timestamps, and restore
          previous backup checkpoints.
        </p>
        <div className="action-row">
          <button
            type="button"
            className="btn btn--primary btn--lg btn--google"
            onClick={() => void signInWithGoogle()}
            disabled={busy}
          >
            <GoogleIcon size={15} className="btn-icon" />
            Sign in with Google
          </button>
          <Link href="/games" className="btn btn--paper btn--lg">
            <span>Browse games</span>
            <span className="arrow-circle arrow-circle--sm" aria-hidden="true">
              <ArrowUpRightIcon size={12} />
            </span>
          </Link>
        </div>
      </section>
    );
  }

  return (
    <div className="account-dashboard">
      <section className="account-profile" aria-label="Account summary">
        <dl className="account-profile-grid">
          <div className="account-profile-item">
            <dt>Email</dt>
            <dd data-testid="account-email">{effectiveEmail}</dd>
          </div>
          {initialLegacyUid !== null && (
            <div className="account-profile-item">
              <dt>Player ID</dt>
              <dd className="account-tabular" data-testid="account-legacy-uid">
                {initialLegacyUid}
              </dd>
            </div>
          )}
          <div className="account-profile-item">
            <dt>Cloud saves</dt>
            <dd className="account-tabular">{saves.length}</dd>
          </div>
          <div className="account-profile-item">
            <dt>Backup checkpoints</dt>
            <dd className="account-tabular">{totalCheckpoints}</dd>
          </div>
        </dl>
      </section>

      {error && (
        <div className="account-feedback account-feedback--error" role="alert">
          <p>{error}</p>
        </div>
      )}

      {feedback && (
        <div className="account-feedback account-feedback--success" role="status" aria-live="polite">
          <p>{feedback}</p>
        </div>
      )}

      {saves.length === 0 ? (
        <div className="catalog-empty">
          <h2 className="catalog-empty-title">No cloud saves yet</h2>
          <p className="catalog-empty-copy">
            Launch any playable title while signed in with Google to start a persistent cloud save
            and automatic backup checkpoints.
          </p>
          <Link href="/games" className="btn btn--primary btn--lg">
            <span>Browse games</span>
            <span className="arrow-circle arrow-circle--sm" aria-hidden="true">
              <ArrowUpRightIcon size={12} />
            </span>
          </Link>
        </div>
      ) : (
        <div className="account-saves-list">
          {saves.map((entry, index) => (
            <article
              key={entry.slug}
              className="account-save-card"
              data-testid={`save-card-${entry.slug}`}
            >
              <div className="account-save-head">
                <div className="account-save-media">
                  <img
                    src={entry.cover}
                    alt={entry.coverAlt}
                    width={160}
                    height={90}
                    className="account-save-cover"
                  />
                </div>

                <div className="account-save-info">
                  <div className="account-save-title-row">
                    <span className="plate-index" aria-hidden="true">
                      {String(index + 1).padStart(2, "0")}
                    </span>
                    <span className={`status-badge status-badge--${entry.status}`}>
                      <span className="status-dot" aria-hidden="true" />
                      {entry.statusLabel}
                    </span>
                  </div>
                  <h2 className="account-save-title">
                    <Link href={`/game/${entry.slug}`} className="account-save-title-link">
                      {entry.title}
                    </Link>
                  </h2>
                </div>

                <div className="account-save-meta">
                  <p className="account-meta-label">Last Played</p>
                  <p className="account-meta-value">
                    {entry.lastPlayedAt ? (
                      <time dateTime={entry.lastPlayedAt}>
                        {formatUtcTimestamp(entry.lastPlayedAt)}
                      </time>
                    ) : (
                      "No active save"
                    )}
                  </p>
                  <Link href={`/game/${entry.slug}`} className="text-link account-open-link">
                    <span>Open game</span>
                    <span className="arrow-circle arrow-circle--sm" aria-hidden="true">
                      <ArrowUpRightIcon size={12} />
                    </span>
                  </Link>
                </div>
              </div>

              <div className="account-backups">
                <div className="account-backups-head">
                  <h3 className="account-backups-title">Backup checkpoints</h3>
                  <span className="account-backups-count account-tabular">
                    {entry.backups.length} {entry.backups.length === 1 ? "snapshot" : "snapshots"}
                  </span>
                </div>
                <p className="account-backups-note">
                  Restoring stores a safety backup of your current save first and fences any older
                  open tab for this title.
                </p>

                {entry.backups.length === 0 ? (
                  <p className="account-backups-empty">
                    No backup checkpoints recorded yet for {entry.title}. Checkpoints are created
                    automatically when sessions start and every 15 minutes during play.
                  </p>
                ) : (
                  <ul className="account-backup-list">
                    {entry.backups.map((backup) => {
                      const rowKey = `${entry.slug}:${backup.id}`;
                      const isRestoring = restoringKey === rowKey;
                      return (
                        <li
                          key={backup.id}
                          className="account-backup-row"
                          data-testid={`backup-row-${backup.id}`}
                        >
                          <div className="account-backup-info">
                            <span className="account-backup-id account-tabular">#{backup.id}</span>
                            <time dateTime={backup.createdAt} className="account-backup-time">
                              {formatUtcTimestamp(backup.createdAt)}
                            </time>
                          </div>
                          <button
                            type="button"
                            className="btn btn--paper account-restore-btn"
                            data-testid={`restore-backup-${backup.id}`}
                            disabled={restoringKey !== null}
                            onClick={() => void handleRestore(entry.slug, entry.title, backup.id)}
                          >
                            {isRestoring ? "Restoring…" : "Restore checkpoint"}
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
