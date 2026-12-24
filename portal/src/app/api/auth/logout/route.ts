import { buildClearSessionCookieHeader } from "@/lib/session-cookie";
import { createSupabaseServerClient } from "@/lib/supabase/server";

export async function POST(): Promise<Response> {
  const supabase = await createSupabaseServerClient();
  if (supabase) {
    await supabase.auth.signOut();
  }
  return new Response(JSON.stringify({ ok: true }), {
    status: 200,
    headers: {
      "content-type": "application/json",
      "cache-control": "no-store",
      "set-cookie": buildClearSessionCookieHeader(),
    },
  });
}
