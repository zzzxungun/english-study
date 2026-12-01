// 단어 카드: 문장 속 단어 하나 → 한글 뜻, 영어 뜻, 유의어, 예문 (Claude Haiku 5.5, 결과는 word_cache에 저장)
// 요청: POST { word: string, sentence: string }
import Anthropic from "npm:@anthropic-ai/sdk@1.9.0";
import { zodOutputFormat } from "npm:@anthropic-ai/sdk@1.9.0/helpers/zod";
import { z } from "npm:zod@3.25.76";
import { handle, HttpError, json, ownerClient, sha1 } from "../_shared/common.ts";

const Card = z.object({
  word: z.string().describe("사전형 (예: jumped → jump)"),
  pos: z.string().describe("품사, 한국어 (동사, 명사, 형용사 …)"),
  ipa: z.string().describe("미국식 IPA"),
  in_context: z.string().describe("이 문장 안에서의 뜻, 한국어 한 줄"),
  ko: z.string().describe("대표 한글 뜻 1~3개, 쉼표로"),
  en: z.string().describe("쉬운 영어 뜻 한 줄"),
  syn: z.array(z.string()).describe("유의어 2~4개 (같은 뜻으로 바꿔 쓸 수 있는 것)"),
  ex: z.string().describe("면접이나 직장 상황의 새 예문 (영상 문장과 다르게)"),
  ex_ko: z.string().describe("예문 해석"),
  note: z.string().nullable().describe("발음 주의, 비슷한 단어와 차이, 격식 등 있으면 한 줄. 없으면 null"),
});

const client = new Anthropic(); // ANTHROPIC_API_KEY (supabase secrets set 으로 등록)

Deno.serve(handle(async (req) => {
  const sb = await ownerClient(req);
  const { word, sentence } = await req.json().catch(() => ({}));
  const w = String(word ?? "").trim().replace(/^[^A-Za-z']+|[^A-Za-z']+$/g, "");
  const s = String(sentence ?? "").slice(0, 600);
  if (!w || w.length > 40) throw new HttpError(400, "단어가 올바르지 않아요");

  const key = `${w.toLowerCase()}|${await sha1(s)}`;
  const cached = await sb.from("word_cache").select("data").eq("key", key).maybeSingle();
  if (cached.data) return json({ ...cached.data.data, cached: true });

  const res = await client.messages.parse({
    model: "claude-haiku-5-5",
    max_tokens: 2000,
    output_config: { effort: "low", format: zodOutputFormat(Card) },
    system: "너는 한국인 영어 학습자를 위한 사전이다. 목표는 영어 면접과 일상 회화. 한국어는 짧고 자연스럽게.",
    messages: [{ role: "user", content: `단어: ${w}\n이 단어가 나온 문장: ${s}\n\n이 문장에서 쓰인 뜻을 기준으로 단어 카드를 만들어 줘.` }],
  });
  if (res.stop_reason === "refusal") throw new HttpError(422, "이 단어는 설명할 수 없어요");
  const card = res.parsed_output;
  if (!card) throw new HttpError(502, "뜻을 만들지 못했어요. 다시 눌러 주세요.");

  await sb.from("word_cache").upsert({ key, word: w.toLowerCase(), data: card });
  return json(card);
}));
