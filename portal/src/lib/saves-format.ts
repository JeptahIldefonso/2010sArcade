import type { GameStatus } from "@/lib/catalog";

export interface AccountBackupEntry {
  id: number;
  createdAt: string;
}

export interface AccountGameSaveEntry {
  slug: string;
  title: string;
  cover: string;
  coverAlt: string;
  status: GameStatus;
  statusLabel: "Playable now" | "In preservation";
  lastPlayedAt: string | null;
  backups: AccountBackupEntry[];
}

export function formatUtcTimestamp(iso: string): string {
  const ms = Date.parse(iso);
  if (Number.isNaN(ms)) return "Unknown";
  return (
    new Intl.DateTimeFormat("en-US", {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      timeZone: "UTC",
    }).format(new Date(ms)) + " UTC"
  );
}
