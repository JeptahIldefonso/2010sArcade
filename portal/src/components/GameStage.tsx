"use client";

import type { RefObject } from "react";
import { getGameBySlug } from "@/lib/catalog";
import type { LaunchState } from "@/components/portal-context";
import { CloseIcon } from "@/components/Icons";

interface GameStageProps {
  launch: LaunchState;
  stageRef: RefObject<HTMLElement | null>;
  onExit: () => void;
}

export function GameStage({ launch, stageRef, onExit }: GameStageProps) {
  const game = getGameBySlug(launch.slug);
  const isGuest = launch.mode === "guest";

  return (
    <section ref={stageRef} className="game-stage" aria-label="Now playing">
      <div className="stage-inner">
        <div className="stage-head">
          <div className="stage-heading">
            <p className="stage-kicker">Now playing</p>
            <div className="stage-title-row">
              <h2 className="stage-title">{game?.title ?? launch.slug}</h2>
              <span className={`stage-mode${isGuest ? " stage-mode--guest" : " stage-mode--cloud"}`}>
                {isGuest ? "Guest session — not saved" : "Cloud save session"}
              </span>
              {isGuest && launch.guestId && (
                <span className="stage-guest-id" title={launch.guestId}>
                  Guest ID: {launch.guestId}
                </span>
              )}
            </div>
          </div>
          <button type="button" className="stage-exit" onClick={onExit}>
            <CloseIcon size={15} />
            Exit game
          </button>
        </div>

        <div className="stage-frame">
          <iframe
            data-testid="game-frame"
            title="2010s Arcade Game"
            src={launch.launchUrl}
            width="960"
            height="640"
            className="stage-iframe"
            allow="fullscreen; autoplay"
          />
        </div>
      </div>
    </section>
  );
}
