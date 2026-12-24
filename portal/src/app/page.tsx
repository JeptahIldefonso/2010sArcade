import { ArcadeShell } from "@/components/ArcadeShell";
import { createSupabaseServerClient } from "@/lib/supabase/server";

export const dynamic = "force-dynamic";

export default async function HomePage() {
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

  return <ArcadeShell initialUserEmail={initialUserEmail} />;
}
