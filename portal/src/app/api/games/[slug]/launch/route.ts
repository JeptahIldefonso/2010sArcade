import { JWKSVerifier } from "@/lib/jwks";
import { handleGameLaunch } from "@/lib/launch";
import { createSupabaseServerClient } from "@/lib/supabase/server";

const verifierCache = new Map<string, JWKSVerifier>();

function getJWKSVerifier(supabaseUrl: string): JWKSVerifier {
  let verifier = verifierCache.get(supabaseUrl);
  if (!verifier) {
    verifier = new JWKSVerifier(supabaseUrl);
    verifierCache.set(supabaseUrl, verifier);
  }
  return verifier;
}

export async function POST(
  request: Request,
  context: { params: Promise<{ slug: string }> },
): Promise<Response> {
  const { slug } = await context.params;
  const secretKeyHex = process.env.APP_SECRET_KEY ?? "";
  const supabaseUrl =
    process.env.SUPABASE_URL || process.env.NEXT_PUBLIC_SUPABASE_URL || "";

  if (!secretKeyHex || !supabaseUrl) {
    return new Response(
      JSON.stringify({ error: "Server auth configuration missing" }),
      {
        status: 500,
        headers: { "content-type": "application/json", "cache-control": "no-store" },
      },
    );
  }

  let accessToken: string | null = null;
  if (!request.headers.get("authorization")) {
    const supabase = await createSupabaseServerClient();
    if (supabase) {
      const {
        data: { session },
      } = await supabase.auth.getSession();
      accessToken = session?.access_token ?? null;
    }
  }

  const verifier = getJWKSVerifier(supabaseUrl);
  return handleGameLaunch(request, slug, {
    secretKeyHex,
    verifier,
    accessToken,
  });
}
