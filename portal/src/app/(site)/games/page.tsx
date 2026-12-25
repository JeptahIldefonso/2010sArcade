import type { Metadata } from "next";
import { CatalogBrowser } from "@/components/CatalogBrowser";

export const metadata: Metadata = {
  title: "Games — 2010s Arcade",
  description:
    "Browse every game in the 2010s Arcade preservation catalog, from titles playable now to games still in preservation.",
};

export default function GamesPage() {
  return (
    <div className="page-shell">
      <div className="container">
        <header className="page-header">
          <p className="page-kicker">Catalog</p>
          <h1 className="page-title">Games</h1>
          <p className="page-lead">
            Every title in the 2010s Arcade catalog, from playable today to still in preservation.
            Search by name or genre, filter by status, and open a game page for details.
          </p>
        </header>
        <CatalogBrowser />
      </div>
    </div>
  );
}
