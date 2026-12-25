import Link from "next/link";
import { GAME_CATALOG, type GameEntry } from "@/lib/catalog";
import { ArrowUpRightIcon } from "@/components/Icons";

interface GameCardProps {
  game: GameEntry;
  className?: string;
}

export function GameCard({ game, className }: GameCardProps) {
  const catalogIndex = GAME_CATALOG.findIndex((entry) => entry.slug === game.slug);
  const plateNumber = catalogIndex >= 0 ? String(catalogIndex + 1).padStart(2, "0") : null;

  return (
    <article
      className={`game-card${className ? ` ${className}` : ""}`}
      data-slug={game.slug}
      data-status={game.status}
    >
      <Link href={`/game/${game.slug}`} className="game-card-link">
        <div className="game-card-media">
          <img
            src={game.cover}
            alt={game.coverAlt}
            width={1280}
            height={720}
            loading="lazy"
            decoding="async"
            className="game-card-cover"
          />
          <span className={`status-badge status-badge--${game.status}`}>
            <span className="status-dot" aria-hidden="true" />
            {game.statusLabel}
          </span>
        </div>
        <div className="game-card-body">
          <div className="game-card-title-row">
            <h3 className="game-card-title">{game.title}</h3>
            {plateNumber && (
              <span className="plate-index" aria-hidden="true">
                {plateNumber}
              </span>
            )}
          </div>
          <p className="game-card-tagline">{game.tagline}</p>
          <div className="game-card-foot">
            <ul className="game-card-tags" aria-label="Genres">
              {game.genres.map((genre) => (
                <li key={genre} className="tag">
                  {genre}
                </li>
              ))}
            </ul>
            <span className="arrow-circle arrow-circle--sm" aria-hidden="true">
              <ArrowUpRightIcon size={12} />
            </span>
          </div>
        </div>
      </Link>
    </article>
  );
}
