import { createSupabaseAdminClient } from "@/lib/supabase/admin";
import { createSupabaseServerClient } from "@/lib/supabase/server";
import { createSupabaseSaveRestoreRepo, handleSaveRestore } from "@/lib/saves";

export async function POST(
  request: Request,
  context: { params: Promise<{ slug: string }> },
): Promise<Response> {
  const { slug } = await context.params;
  const supabase = await createSupabaseServerClient();
  if (!supabase) {
    return new Response(
      JSON.stringify({ error: "Server auth configuration missing" }),
      {
        status: 500,
        headers: { "content-type": "application/json", "cache-control": "no-store" },
      },
    );
  }

  const {
    data: { user },
    error: authError,
  } = await supabase.auth.getUser();

  if (authError || !user) {
    return new Response(JSON.stringify({ error: "Authentication required" }), {
      status: 401,
      headers: { "content-type": "application/json", "cache-control": "no-store" },
    });
  }

  const admin = createSupabaseAdminClient();
  if (!admin) {
    return new Response(
      JSON.stringify({ error: "Server save restore configuration missing" }),
      {
        status: 500,
        headers: { "content-type": "application/json", "cache-control": "no-store" },
      },
    );
  }

  return handleSaveRestore(request, slug, {
    authenticatedUserId: user.id,
    repo: createSupabaseSaveRestoreRepo(admin),
  });
}
