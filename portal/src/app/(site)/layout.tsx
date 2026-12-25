import type { ReactNode } from "react";
import { PortalChrome } from "@/components/PortalChrome";
import { createSupabaseServerClient } from "@/lib/supabase/server";

export const dynamic = "force-dynamic";

export default async function SiteLayout({ children }: { children: ReactNode }) {
  let initialUserEmail: string | null = null;
  try {
    const supabase = await createSupabaseServerClient();
    if (supabase) {
      const {
        data: { user },
      } = await supabase.auth.getUser();
      initialUserEmail = user?.email ?? null;
    }
  } catch {
    initialUserEmail = null;
  }

  return <PortalChrome initialUserEmail={initialUserEmail}>{children}</PortalChrome>;
}
