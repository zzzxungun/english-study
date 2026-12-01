// Edge Function 공통: CORS, 응답, 학습자(owner·member)만 통과시키는 로그인 검사
import { createClient, type SupabaseClient } from "npm:@supabase/supabase-js@2.119.0";

export const cors = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};

export function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { ...cors, "Content-Type": "application/json" } });
}

export class HttpError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/** 요청한 사람의 로그인 토큰으로 DB에 접속하고, 학습자(owner·member)인지 확인한다. RLS가 그대로 적용된다. */
export async function ownerClient(req: Request): Promise<SupabaseClient> {
  const auth = req.headers.get("Authorization");
  if (!auth) throw new HttpError(401, "로그인이 필요해요");
  const sb = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_ANON_KEY")!, {
    global: { headers: { Authorization: auth } },
    auth: { persistSession: false },
  });
  const { data, error } = await sb.rpc("is_learner");
  if (error || data !== true) throw new HttpError(403, "이 계정은 사용할 수 없어요");
  return sb;
}

export function handle(fn: (req: Request) => Promise<Response>) {
  return async (req: Request) => {
    if (req.method === "OPTIONS") return new Response("ok", { headers: cors });
    if (req.method !== "POST") return json({ error: "POST만 받아요" }, 405);
    try {
      return await fn(req);
    } catch (e) {
      if (e instanceof HttpError) return json({ error: e.message }, e.status);
      console.error(e);
      return json({ error: "서버 오류가 났어요. 잠시 뒤 다시 시도해 주세요." }, 500);
    }
  };
}

export async function sha1(text: string): Promise<string> {
  const buf = await crypto.subtle.digest("SHA-1", new TextEncoder().encode(text));
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("").slice(0, 16);
}
