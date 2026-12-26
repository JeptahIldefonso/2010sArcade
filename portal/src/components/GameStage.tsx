"use client";

import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { getGameBySlug } from "@/lib/catalog";
import type { LaunchState } from "@/components/portal-context";
import {
  CloseIcon,
  MaximizeIcon,
  MinimizeIcon,
  ReloadIcon,
  TheaterIcon,
  VolumeIcon,
  VolumeMuteIcon,
} from "@/components/Icons";

interface GameStageProps {
  launch: LaunchState;
  stageRef: RefObject<HTMLElement | null>;
  onExit: () => void;
}

export function GameStage({ launch, stageRef, onExit }: GameStageProps) {
  const game = getGameBySlug(launch.slug);
  const isGuest = launch.mode === "guest";
  const shellRef = useRef<HTMLDivElement>(null);
  const iframeRef = useRef<HTMLIFrameElement>(null);

  const [reloadCount, setReloadCount] = useState(0);
  const [frameLoaded, setFrameLoaded] = useState(false);
  const [muted, setMuted] = useState(false);
  const [theater, setTheater] = useState(false);
  const [isFullscreen, setIsFullscreen] = useState(false);

  const postMuteState = useCallback((nextMuted: boolean) => {
    const frameWindow = iframeRef.current?.contentWindow;
    if (!frameWindow) return;
    try {
      frameWindow.postMessage(
        { type: "arcade:mute", muted: nextMuted },
        window.location.origin,
      );
    } catch {
      // Ignore cross-frame messaging errors.
    }
  }, []);

  const handleToggleMute = useCallback(() => {
    setMuted((prev) => {
      const next = !prev;
      postMuteState(next);
      return next;
    });
  }, [postMuteState]);

  const handleReload = useCallback(() => {
    setFrameLoaded(false);
    setReloadCount((count) => count + 1);
  }, []);

  const handleToggleTheater = useCallback(() => {
    setTheater((prev) => !prev);
  }, []);

  const handleToggleFullscreen = useCallback(async () => {
    const target = shellRef.current;
    if (!target) return;

    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen();
        return;
      }
      if (typeof target.requestFullscreen === "function") {
        await target.requestFullscreen();
        return;
      }
    } catch {
      // Fall back to asking the inner Ruffle player to enter fullscreen.
    }

    const frameWindow = iframeRef.current?.contentWindow;
    if (frameWindow) {
      try {
        frameWindow.postMessage({ type: "arcade:fullscreen" }, window.location.origin);
      } catch {
        // Ignore if unsupported.
      }
    }
  }, []);

  useEffect(() => {
    const onFullscreenChange = () => {
      setIsFullscreen(document.fullscreenElement === shellRef.current);
    };
    document.addEventListener("fullscreenchange", onFullscreenChange);
    return () => document.removeEventListener("fullscreenchange", onFullscreenChange);
  }, []);

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if (event.origin !== window.location.origin) return;
      const data = event.data as { type?: string } | null;
      if (data?.type === "arcade:ready") {
        setFrameLoaded(true);
        postMuteState(muted);
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [muted, postMuteState]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable)
      ) {
        return;
      }
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const key = event.key.toLowerCase();
      if (key === "f") {
        event.preventDefault();
        void handleToggleFullscreen();
      } else if (key === "m") {
        event.preventDefault();
        handleToggleMute();
      } else if (key === "t") {
        event.preventDefault();
        handleToggleTheater();
      } else if (key === "r") {
        event.preventDefault();
        handleReload();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [handleReload, handleToggleFullscreen, handleToggleMute, handleToggleTheater]);

  return (
    <section
      ref={stageRef}
      className={`game-stage${theater ? " game-stage--theater" : ""}`}
      aria-label="Now playing"
    >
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

        <div
          ref={shellRef}
          className={`stage-shell${theater ? " stage-shell--theater" : ""}${isFullscreen ? " stage-shell--fullscreen" : ""}`}
        >
          <div className="stage-viewport">
            <iframe
              key={`${launch.slug}-${reloadCount}`}
              ref={iframeRef}
              data-testid="game-frame"
              title="2010s Arcade Game"
              src={launch.launchUrl}
              width="960"
              height="640"
              className="stage-iframe"
              allow="fullscreen; autoplay"
              allowFullScreen
              onLoad={() => {
                setFrameLoaded(true);
                postMuteState(muted);
              }}
            />
            {!frameLoaded && (
              <div className="stage-loading" role="status" aria-live="polite">
                <p className="stage-loading-kicker">Launching runtime</p>
                <p className="stage-loading-title">{game?.title ?? launch.slug}</p>
                <span className="stage-loading-bar" aria-hidden="true" />
              </div>
            )}
          </div>

          <div className="stage-controls" role="toolbar" aria-label="Game player controls">
            <div className="stage-meta">
              <span className={`stage-status-dot${frameLoaded ? " stage-status-dot--live" : ""}`} aria-hidden="true" />
              <span className="stage-meta-label">
                {frameLoaded ? "Ruffle WASM" : "Loading runtime"}
              </span>
              <span className="stage-meta-sep" aria-hidden="true">·</span>
              <span className="stage-meta-detail">
                {isGuest ? "In-memory" : "Cloud synced"}
              </span>
            </div>

            <div className="stage-actions">
              <button
                type="button"
                className="stage-ctrl"
                onClick={handleToggleMute}
                aria-pressed={muted}
                aria-label={muted ? "Unmute audio (M)" : "Mute audio (M)"}
                title={muted ? "Unmute (M)" : "Mute (M)"}
              >
                {muted ? <VolumeMuteIcon size={15} /> : <VolumeIcon size={15} />}
                <span className="stage-ctrl-label">{muted ? "Muted" : "Audio"}</span>
              </button>

              <button
                type="button"
                className="stage-ctrl"
                onClick={handleReload}
                aria-label="Reload game (R)"
                title="Reload game (R)"
              >
                <ReloadIcon size={15} />
                <span className="stage-ctrl-label">Reload</span>
              </button>

              <button
                type="button"
                className={`stage-ctrl${theater ? " stage-ctrl--active" : ""}`}
                onClick={handleToggleTheater}
                aria-pressed={theater}
                aria-label={theater ? "Exit theater mode (T)" : "Theater mode (T)"}
                title={theater ? "Default view (T)" : "Theater mode (T)"}
              >
                <TheaterIcon size={15} />
                <span className="stage-ctrl-label">{theater ? "Standard" : "Theater"}</span>
              </button>

              <button
                type="button"
                className="stage-ctrl stage-ctrl--primary"
                onClick={() => void handleToggleFullscreen()}
                aria-pressed={isFullscreen}
                aria-label={isFullscreen ? "Exit fullscreen (F)" : "Enter fullscreen (F)"}
                title={isFullscreen ? "Exit fullscreen (Esc)" : "Fullscreen (F)"}
              >
                {isFullscreen ? <MinimizeIcon size={15} /> : <MaximizeIcon size={15} />}
                <span className="stage-ctrl-label">{isFullscreen ? "Exit full" : "Fullscreen"}</span>
              </button>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
