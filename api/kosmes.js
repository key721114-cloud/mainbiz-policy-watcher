// 중진공(KOSMES) 공지 목록 중계 (Vercel 함수, 서울 리전).
//
// GitHub Actions(해외 리전)에서 www.kosmes.or.kr 접속이 ConnectTimeout으로 자주
// 실패해서, 수집기가 직접 접속에 실패했을 때만 이 함수를 거친다
// (crawl_targets.yaml의 relay_url).
// 인증이 없으므로 아무 주소나 대신 호출해주는 프록시가 되지 않게
// 대상 URL은 고정하고, 목록 조회에 쓰는 필드만 통과시킨다.

const TARGET = "https://www.kosmes.or.kr/sh/nts/notice_list.json";
const FIELDS = ["pageCount", "rowCount", "param", "bKind", "activatedTab", "nowPage", "searchG", "searchT", "code"];

module.exports = async (req, res) => {
  if (req.method !== "POST") {
    return res.status(405).json({ error: "POST만 허용" });
  }
  const input = req.body || {};
  const form = new URLSearchParams();
  for (const key of FIELDS) {
    if (input[key] !== undefined) form.set(key, String(input[key]).slice(0, 100));
  }
  try {
    const r = await fetch(TARGET, {
      method: "POST",
      headers: { "User-Agent": "Mozilla/5.0 (compatible; MainbizPolicyWatcher/1.0)" },
      body: form,
      signal: AbortSignal.timeout(25000),
    });
    res.status(r.status).setHeader("Content-Type", "application/json; charset=utf-8");
    return res.send(await r.text());
  } catch (e) {
    return res.status(502).json({ error: String((e.cause && e.cause.code) || e.name) });
  }
};
