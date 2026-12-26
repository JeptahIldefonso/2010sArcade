import { NextResponse } from "next/server";
import { createSupabaseServerClient } from "@/lib/supabase/server";

const SAFE_HOST_REGEX = /^[a-zA-Z0-9.:-]+$/;

function resolveRequestOrigin(request: Request): string {
  const url = new URL(request.url);
  const forwardedProto = request.headers.get("x-forwarded-proto")?.split(",")[0]?.trim();
  const forwardedHost = request.headers.get("x-forwarded-host")?.split(",")[0]?.trim();
  const hostHeader = request.headers.get("host")?.trim();

  const proto =
    forwardedProto === "https" || forwardedProto === "http"
      ? forwardedProto
      : url.protocol === "https:"
        ? "https"
        : "http";
  const candidateHost = forwardedHost || hostHeader || "";
  if (candidateHost && SAFE_HOST_REGEX.test(candidateHost)) {
    return `${proto}://${candidateHost}`;
  }
  return url.origin;
}

export async function GET(request: Request): Promise<Response> {
  const { searchParams } = new URL(request.url);
  const origin = resolveRequestOrigin(request);
  const code = searchParams.get("code");

  if (code) {
    const supabase = await createSupabaseServerClient();
    if (supabase) {
      const { error } = await supabase.auth.exchangeCodeForSession(code);
      if (error) {
        return NextResponse.redirect(
          `${origin}/?auth_error=${encodeURIComponent(error.message)}`,
        );
      }
    }
  }

  return NextResponse.redirect(`${origin}/`);
}
