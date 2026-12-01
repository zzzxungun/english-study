// 직접 추가한 구간에 주석 달기: 핵심 문장·해석·발음·표현 카드·미션 (Claude Opus 5.5)
// 요청: POST { lesson_id: string, seg_id: string }  → 주석이 붙은 구간을 DB에 저장하고 돌려준다
import Anthropic from "npm:@anthropic-ai/sdk@1.9.0";
import { zodOutputFormat } from "npm:@anthropic-ai/sdk@1.9.0/helpers/zod";
import { z } from "npm:zod@3.25.76";
import { handle, HttpError, json, ownerClient } from "../_shared/common.ts";

const Pron = z.object({
  stress: z.string().describe("강세 음절 대문자. 예: we got FUND-ed in SEV-en MIN-utes"),
  sound: z.array(z.string()).describe("연음·축약·flap T를 한글로. 예: out of → 아우러브 (flap T + 연음)"),
  tone: z.string().describe("↗ / ↘ / →"),
  tip: z.string().nullable(),
});
const Plan = z.object({
  title: z.string(),
  titleKo: z.string(),
  context: z.string().describe("앞 내용을 모르는 사람을 위한 한국어 배경 1~2문장"),
  why: z.string().describe("면접 연결. 예: 비판을 받은 경험 → “Tell me about a time …”"),
  mission: z.object({ q: z.string(), hint: z.string() }),
  sentences: z.array(z.object({
    i: z.number().int(),
    key: z.boolean(),
    ko: z.string(),
    fix: z.string().nullable(),
    pron: Pron.nullable(),
  })).describe("핵심 문장 5~12개"),
  expressions: z.array(z.object({
    phrase: z.string(),
    i: z.number().int(),
    match: z.string().describe("문장 i에 글자 그대로 들어 있는 부분"),
    kind: z.enum(["word", "phrasal verb", "idiom", "collocation", "discourse marker"]),
    ko: z.string(),
    en: z.string(),
    syn: z.array(z.string()),
    ex: z.string().describe("면접·직장 상황의 새 예문"),
    note: z.string().nullable(),
  })).describe("표현 카드 4~10개"),
});

const SYSTEM = `너는 한국인 학습자를 위한 영어 스피킹 레슨을 만든다.
학습자: 미국 유학 경험, 듣기·읽기는 되지만 말하기를 잊어버림. 목표는 영어 면접(메인)과 일상 대화.
새 단어보다 덩어리 표현, 구동사, 담화 표지, 면접에 쓸 문장 구조를 우선한다. 한국어는 짧고 자연스럽게.
- sentences: 핵심 문장에 key=true와 자연스러운 한국어 해석(ko). 절반 이상에 pron. 자막 오류는 fix에 "자막 오류: …"
- expressions: 면접·일상에서 바로 쓸 덩어리. match는 그 문장에 글자 그대로 있어야 한다. phrase는 사전형.
- mission.q: 이 구간 구조를 써서 1분 동안 답할 영어 면접 질문. hint: 구간에서 가져온 덩어리 3~4개를 " / "로.`;

const client = new Anthropic();

type Sentence = { t: number; spk: string; text: string; key?: boolean; ko?: string; fix?: string; pron?: unknown };
type Segment = { id: string; sentences: Sentence[]; expressions?: unknown[]; [k: string]: unknown };

Deno.serve(handle(async (req) => {
  const sb = await ownerClient(req);
  const { lesson_id, seg_id } = await req.json().catch(() => ({}));
  const { data: lesson, error } = await sb.from("lessons").select("id,title,meta,segments").eq("id", lesson_id).maybeSingle();
  if (error || !lesson) throw new HttpError(404, "레슨을 찾지 못했어요");
  const segments = lesson.segments as Segment[];
  const seg = segments.find((s) => s.id === seg_id);
  if (!seg) throw new HttpError(404, "구간을 찾지 못했어요");
  if (seg.sentences.length > 140) throw new HttpError(400, "구간이 너무 길어요 (10분 이하로 잡아 주세요)");

  const lines = seg.sentences.map((s, i) => `[${i}] ${s.spk ? s.spk + ": " : ""}${s.text}`).join("\n");
  const res = await client.beta.messages.parse({
    model: "claude-opus-5-5",
    max_tokens: 16000,
    betas: ["server-side-fallback-2026-07-01"],
    fallbacks: "default",
    output_config: { effort: "low", format: zodOutputFormat(Plan) },
    system: SYSTEM,
    messages: [{ role: "user", content: `영상: ${lesson.title}\n\n구간 대본:\n${lines}` }],
  });
  if (res.stop_reason === "refusal") throw new HttpError(422, "이 구간은 주석을 만들 수 없어요");
  const plan = res.parsed_output;
  if (!plan) throw new HttpError(502, "주석을 만들지 못했어요. 다시 시도해 주세요.");

  // 문장 번호 → 실제 문장에 붙이기 (범위 밖·match 불일치는 버림)
  const sents = seg.sentences.map(({ t, spk, text }) => ({ t, spk, text })) as Sentence[];
  for (const n of plan.sentences) {
    const s = sents[n.i];
    if (!s) continue;
    if (n.key) s.key = true;
    s.ko = n.ko;
    if (n.fix) s.fix = n.fix;
    if (n.pron) s.pron = n.pron;
  }
  const expressions = plan.expressions
    .filter((e) => sents[e.i] && sents[e.i].text.toLowerCase().includes(e.match.toLowerCase()))
    .map(({ i, note, ...e }) => ({ ...e, ...(note ? { note } : {}), t: sents[i].t }));

  const updated: Segment = {
    ...seg,
    title: plan.title, titleKo: plan.titleKo, context: plan.context, why: plan.why, mission: plan.mission,
    sentences: sents, expressions, annotated: true,
  };
  const next = segments.map((s) => (s.id === seg_id ? updated : s));
  const up = await sb.from("lessons").update({ segments: next, updated_at: new Date().toISOString() }).eq("id", lesson_id);
  if (up.error) throw new HttpError(500, "저장하지 못했어요");
  return json(updated);
}));
