// 공공 API 중계 (Vercel 함수, 서울 리전).
//
// GitHub Actions(해외 리전)에서 apis.data.go.kr / www.bizinfo.go.kr 접속이
// ConnectTimeout으로 자주 실패(API 수집 실행의 약 2/3)해서, 수집기가 직접 접속에
// 실패했을 때만 이 함수를 거친다 (src/common/relay.py).
// 인증이 없으므로 아무 주소나 대신 호출해주는 프록시가 되지 않게 대상 호스트를 고정한다.
// 서비스키는 URL이 아니라 POST 본문으로 받아서 요청 로그에 남지 않는다.

const ALLOWED_HOSTS = new Set(["apis.data.go.kr", "www.bizinfo.go.kr"]);

module.exports = async (req, res) => {
  if (req.method !== "POST") {
    return res.status(405).json({ error: "POST만 허용" });
  }
  let target;
  try {
    target = new URL(String((req.body || {}).url || ""));
  } catch (e) {
    return res.status(400).json({ error: "url 형식 오류" });
  }
  if (target.protocol !== "https:" || !ALLOWED_HOSTS.has(target.hostname)) {
    return res.status(403).json({ error: "허용되지 않은 호스트" });
  }
  try {
    const r = await fetch(target, {
      headers: { "User-Agent": "Mozilla/5.0 (compatible; MainbizPolicyWatcher/1.0)" },
      signal: AbortSignal.timeout(50000),
    });
    res.status(r.status);
    res.setHeader("Content-Type", r.headers.get("content-type") || "application/octet-stream");
    return res.send(Buffer.from(await r.arrayBuffer()));
  } catch (e) {
    res.setHeader("X-Relay-Error", "1");
    return res.status(502).json({ error: String((e.cause && e.cause.code) || e.name) });
  }
};
