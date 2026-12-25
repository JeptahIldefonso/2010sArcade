"use client";

import { useMemo, useState } from "react";
import { GAME_CATALOG, type GameEntry, type GameStatus } from "@/lib/catalog";
import { GameCard } from "@/components/GameCard";
import { SearchIcon } from "@/components/Icons";

type StatusFilter = "all" | GameStatus;
type SortOption = "playable" | "az" | "za";

const STATUS_FILTERS: ReadonlyArray<{ value: StatusFilter; label: string }> = [
  { value: "all", label: "All" },
  { value: "playable", label: "Playable now" },
  { value: "in_preservation", label: "In preservation" },
];

function sortGames(games: GameEntry[], sort: SortOption): GameEntry[] {
  return [...games].sort((a, b) => {
    if (sort === "az") return a.title.localeCompare(b.title);
    if (sort === "za") return b.title.localeCompare(a.title);
    const rank = (status: GameStatus) => (status === "playable" ? 0 : 1);
    return rank(a.status) - rank(b.status) || a.title.localeCompare(b.title);
  });
}

export function CatalogBrowser() {
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState<StatusFilter>("all");
  const [sort, setSort] = useState<SortOption>("playable");

  const filteredGames = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const matches = GAME_CATALOG.filter((game) => {
      if (status !== "all" && game.status !== status) return false;
      if (!needle) return true;
      const haystack = [game.title, game.tagline, game.description, ...game.genres]
        .join(" ")
        .toLowerCase();
      return haystack.includes(needle);
    });
    return sortGames(matches, sort);
  }, [query, status, sort]);

  const hasActiveFilters = query.trim().length > 0 || status !== "all" || sort !== "playable";

  function clearFilters() {
    setQuery("");
    setStatus("all");
    setSort("playable");
  }

  return (
    <div className="catalog-browser">
      <div className="catalog-toolbar">
        <div className="search-field">
          <label htmlFor="catalog-search" className="sr-only">
            Search games
          </label>
          <SearchIcon size={17} className="search-field-icon" />
          <input
            id="catalog-search"
            type="search"
            className="search-input"
            placeholder="Search games or genres…"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            autoComplete="off"
          />
        </div>

        <div className="filter-chips" role="group" aria-label="Filter by status">
          {STATUS_FILTERS.map((filter) => (
            <button
              key={filter.value}
              type="button"
              className={`filter-chip${status === filter.value ? " filter-chip--active" : ""}`}
              aria-pressed={status === filter.value}
              onClick={() => setStatus(filter.value)}
            >
              {filter.label}
            </button>
          ))}
        </div>

        <div className="sort-field">
          <label htmlFor="catalog-sort" className="sort-label">
            Sort
          </label>
          <select
            id="catalog-sort"
            className="sort-select"
            aria-label="Sort games"
            value={sort}
            onChange={(event) => setSort(event.target.value as SortOption)}
          >
            <option value="playable">Playable first</option>
            <option value="az">Title A–Z</option>
            <option value="za">Title Z–A</option>
          </select>
        </div>
      </div>

      <div className="catalog-summary">
        <p className="results-count" aria-live="polite">
          Showing {filteredGames.length} of {GAME_CATALOG.length} games
        </p>
        {hasActiveFilters && (
          <button type="button" className="text-button" onClick={clearFilters}>
            Reset view
          </button>
        )}
      </div>

      {filteredGames.length > 0 ? (
        <div className="game-grid">
          {filteredGames.map((game) => (
            <GameCard key={game.slug} game={game} />
          ))}
        </div>
      ) : (
        <div className="catalog-empty">
          <h2 className="catalog-empty-title">No games match those filters</h2>
          <p className="catalog-empty-copy">
            Try a different search term or status filter to see the rest of the catalog.
          </p>
          <button type="button" className="btn btn--primary" onClick={clearFilters}>
            Clear filters
          </button>
        </div>
      )}
    </div>
  );
}
