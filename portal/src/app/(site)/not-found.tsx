import Link from "next/link";
import { ArrowUpRightIcon } from "@/components/Icons";

export default function SiteNotFound() {
  return (
    <div className="not-found">
      <div className="container not-found-inner">
        <p className="not-found-code">404</p>
        <h1 className="not-found-title">Game not found</h1>
        <p className="not-found-copy">
          That game is not in the 2010s Arcade catalog. Browse the catalog to see what is playable
          now and what is still in preservation.
        </p>
        <Link href="/games" className="btn btn--primary btn--lg">
          <span>Back to all games</span>
          <span className="arrow-circle arrow-circle--sm" aria-hidden="true">
            <ArrowUpRightIcon size={12} />
          </span>
        </Link>
      </div>
    </div>
  );
}
