"use client";

import { createContext, useContext } from "react";

export type LaunchMode = "user" | "guest";

export interface LaunchState {
  slug: string;
  mode: LaunchMode;
  launchUrl: string;
  guestId: string | null;
}

export interface PortalContextValue {
  userEmail: string | null;
  isLoggedIn: boolean;
  busy: boolean;
  launch: LaunchState | null;
  signInWithGoogle: () => Promise<void>;
  logout: () => Promise<void>;
  launchGame: (slug: string, mode: LaunchMode) => Promise<void>;
  closeGame: () => void;
}

export const PortalContext = createContext<PortalContextValue | null>(null);

export function usePortal(): PortalContextValue {
  const context = useContext(PortalContext);
  if (!context) {
    throw new Error("usePortal must be used inside PortalChrome");
  }
  return context;
}
