import Link from "next/link";
import type { GameEntry } from "@/lib/catalog";

interface GameCardProps {
  game: GameEntry;
  className?: string;
}

export function GameCard({ game, className }: GameCardProps) {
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
          <h3 className="game-card-title">{game.title}</h3>
          <p className="game-card-tagline">{game.tagline}</p>
          <ul className="game-card-tags" aria-label="Genres">
            {game.genres.map((genre) => (
              <li key={genre} className="tag">
                {genre}
              </li>
            ))}
          </ul>
        </div>
      </Link>
    </article>
  );
}
