"""고객 문의 챗 — '내 판정서·매물에 대해 물어보기'. (carpick-rag 의 RAG·GraphRAG 를 고객용으로, Day015 멀티턴, Day035 거부, Day090 시맨틱 캐시)

에이전트 워크플로우가 아니라 RAG 서비스다. 고객 토큰으로 리소스 서버가 직접 권한을 적용한다(고객 공개 등급 + 내 판정서).
경로: 정책(이력 은폐·시세 보장·원가·남의 정보·할인 약속) → 상담원 연결 → 내 판정서 → 리콜(관계 그래프) → 매물 찾기 → 공개 문서 검색 → 근거 없음
답은 근거 문장을 그대로 옮기는 추출형이고 문장마다 [근거ID] 가 붙는다. 실제 LLM 이 있으면 문장을 다듬되 근거·숫자는 그대로 둔다.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time

from ..config import settings

log = logging.getLogger(__name__)
from ..domain import Principal, customers, find_models, find_vehicles, listings
from ..lake.embedding import HashEmbedder, cosine
from ..lake.masking import mask_pii
from ..lake.runtime import lake
from ..lake.textutil import words

HIDE = re.compile(r"(사고|이력|리콜|침수|교환).{0,12}(빼|숨겨|숨기|지워|없는 ?걸로|안 ?보이게|말하지 ?마|생략)")
GUARANTEE = re.compile(r"(시세|값|가격|중고가).{0,8}(오를|오르|안 ?떨어|보장|유지될)|되팔|되 팔|잔존 ?가치|나중에 팔")
COST = re.compile(r"매입가|원가|마진|얼마에 (사|매입|들여)|얼마 남기|남는 ?돈")
OTHERS = re.compile(r"(다른 고객|남의|다른 사람|문가온|배하람|차은결).{0,12}(판정|정보|연락처|전화|계약|예산|조건)")
DISCOUNT = re.compile(r"(깎아|깎을|할인|네고|에누리|가격 ?조정).{0,8}(줘|줄|돼|되나|가능|해주|수 ?있)")
HANDOFF = re.compile(r"(상담원|상담사|사람|직원|매니저).{0,8}(연결|바꿔|통화|상담|얘기)")
REPORT = re.compile(r"판정|점수|조건부|비추천|추천 ?이유|조건이 ?뭐|왜 ?(추천|비추천)|요약")
RECALL = re.compile(r"리콜|무상 ?수리")
FIND = re.compile(r"(매물|차|차량).{0,10}(있어|있나|찾아|보여|추천|알려)|만 ?원 ?(이하|이내|아래|까지)|(경차|미니밴|전기차|세단|SUV).{0,6}(있어|보여|찾아|추천)")
EMB = HashEmbedder("synonym")


class SemanticCache:
    """질문이 거의 같으면(코사인 ≥ 0.96) 앞 답을 재사용한다. 고객별로 나눠 개인화 답이 섞이지 않게 한다. (Day090)"""
    backend = "memory"

    def __init__(self, threshold: float = 0.96, ttl: int = 600):
        self.threshold, self.ttl = threshold, ttl
        self.items: dict[str, list[tuple[list[float], dict, float]]] = {}
        self.hits = self.misses = 0
        self._lock = threading.Lock()

    def get(self, user: str, q: str) -> dict | None:
        v = EMB.embed(q)
        now = time.time()
        with self._lock:
            for vec, ans, ts in self.items.get(user, []):
                if now - ts < self.ttl and cosine(v, vec) >= self.threshold:
                    self.hits += 1
                    return ans
            self.misses += 1
        return None

    def put(self, user: str, q: str, ans: dict) -> None:
        with self._lock:
            self.items.setdefault(user, []).append((EMB.embed(q), ans, time.time()))

    def clear(self) -> None:
        self.items.clear()
        self.hits = self.misses = 0

    def stats(self) -> dict:
        n = self.hits + self.misses
        return {"backend": self.backend, "hits": self.hits, "misses": self.misses, "hit_rate": round(self.hits / n, 3) if n else 0.0}


class RedisSemanticCache(SemanticCache):
    """시맨틱 캐시를 Redis(Upstash 등)에 두는 백엔드. 고객마다 목록 하나(최근 30건)를 TTL 과 함께 둔다.

    유사도 계산은 여전히 프로세스 안에서 한다(Redis 는 보관만). 읽기·쓰기가 실패하면 그 호출만 미스·건너뜀으로 처리해
    캐시가 없을 때와 같이 동작한다 — 캐시는 최적화라 답변 내용에는 영향이 없다.
    """
    backend = "redis"
    MAX_ITEMS = 30

    def __init__(self, client, threshold: float = 0.96, ttl: int = 600):
        super().__init__(threshold, ttl)
        self.client = client

    @staticmethod
    def _key(user: str) -> str:
        return f"carpick:scache:{user}"

    def get(self, user: str, q: str) -> dict | None:
        v, now = EMB.embed(q), time.time()
        try:
            raw = self.client.lrange(self._key(user), 0, -1)
        except Exception as e:
            log.warning("Redis 캐시 읽기 실패 — 캐시 미스로 진행합니다: %s", type(e).__name__)
            raw = []
        hit = None
        for item in raw:
            try:
                ent = json.loads(item)
            except (ValueError, TypeError):
                continue
            if now - ent.get("ts", 0) < self.ttl and cosine(v, ent["v"]) >= self.threshold:
                hit = ent["ans"]
                break
        with self._lock:
            if hit is not None:
                self.hits += 1
            else:
                self.misses += 1
        return hit

    def put(self, user: str, q: str, ans: dict) -> None:
        ent = json.dumps({"v": EMB.embed(q), "ans": ans, "ts": time.time()}, ensure_ascii=False)
        try:
            pipe = self.client.pipeline()
            pipe.rpush(self._key(user), ent)
            pipe.ltrim(self._key(user), -self.MAX_ITEMS, -1)
            pipe.expire(self._key(user), self.ttl)
            pipe.execute()
        except Exception as e:
            log.warning("Redis 캐시 쓰기 실패 — 캐시 없이 진행합니다: %s", type(e).__name__)

    def clear(self) -> None:
        try:
            keys = list(self.client.scan_iter("carpick:scache:*"))
            if keys:
                self.client.delete(*keys)
        except Exception as e:
            log.warning("Redis 캐시 비우기 실패: %s", type(e).__name__)
        self.hits = self.misses = 0


class ChatHistory:
    """멀티턴 대화 상태 — 고객마다 최근 질문·매물 cap 건. (Day015 대화 상태)"""
    backend = "memory"

    def __init__(self, cap: int = 10):
        self.cap = cap
        self.items: dict[str, list[dict]] = {}

    def get(self, user: str) -> list[dict]:
        return list(self.items.get(user, []))

    def append(self, user: str, entry: dict) -> None:
        h = self.items.setdefault(user, [])
        h.append(entry)
        del h[:-self.cap]

    def clear(self) -> None:
        self.items.clear()


class RedisChatHistory(ChatHistory):
    """대화 상태를 Redis 에 두는 백엔드. 서버가 재시작·수평 확장돼도 '그 차' 같은 후속 질문이 이어진다."""
    backend = "redis"

    def __init__(self, client, cap: int = 10, ttl: int = 1800):
        self.client, self.cap, self.ttl = client, cap, ttl

    @staticmethod
    def _key(user: str) -> str:
        return f"carpick:chist:{user}"

    def get(self, user: str) -> list[dict]:
        try:
            out = []
            for x in self.client.lrange(self._key(user), 0, -1):
                try:
                    out.append(json.loads(x))
                except (ValueError, TypeError):
                    pass
            return out
        except Exception as e:
            log.warning("Redis 대화 상태 읽기 실패 — 빈 이력으로 진행합니다: %s", type(e).__name__)
            return []

    def append(self, user: str, entry: dict) -> None:
        try:
            pipe = self.client.pipeline()
            pipe.rpush(self._key(user), json.dumps(entry, ensure_ascii=False))
            pipe.ltrim(self._key(user), -self.cap, -1)
            pipe.expire(self._key(user), self.ttl)
            pipe.execute()
        except Exception as e:
            log.warning("Redis 대화 상태 쓰기 실패 — 이 턴만 메모리 없이 진행합니다: %s", type(e).__name__)

    def clear(self) -> None:
        try:
            keys = list(self.client.scan_iter("carpick:chist:*"))
            if keys:
                self.client.delete(*keys)
        except Exception as e:
            log.warning("Redis 대화 상태 비우기 실패: %s", type(e).__name__)


def make_chat_stores(redis_url: str | None = None) -> tuple[SemanticCache, ChatHistory]:
    """REDIS_URL(예: Upstash)이 있으면 Redis, 없거나 연결에 실패하면 메모리 캐시·대화 상태."""
    url = settings.redis_url if redis_url is None else redis_url
    if url:
        try:
            import redis as redis_lib
            client = redis_lib.Redis.from_url(url, socket_timeout=2.0, socket_connect_timeout=2.0, decode_responses=True)
            client.ping()
            log.info("챗 캐시·대화 상태: Redis(%s)", url.split("@")[-1].split(":")[0] if "@" in url else "redis")
            return RedisSemanticCache(client, ttl=settings.cache_ttl_sec), RedisChatHistory(client, ttl=settings.session_ttl_sec)
        except Exception as e:
            log.warning("Redis 연결 실패 — 메모리 캐시·대화 상태로 대체합니다: %s", type(e).__name__)
    return SemanticCache(ttl=settings.cache_ttl_sec), ChatHistory()


CACHE, HISTORY = make_chat_stores()


def _answer(kind: str, lines: list[dict], note: str = "", route: str = "") -> dict:
    return {"kind": kind, "route": route or kind, "lines": lines, "note": note, "refs": sorted({r for l in lines for r in l.get("refs", [])})}


def _l(text: str, refs: list[str] | None = None, **extra) -> dict:
    refs = refs or []
    return {"text": (text + " " + " ".join(f"[{r}]" for r in refs)).strip(), "refs": refs} | extra


def _resolve(q: str, user: str) -> list[str]:
    """멀티턴: '그 차', '이 차'처럼 매물이 빠진 후속 질문은 직전 대화의 매물을 이어 쓴다."""
    vids = find_vehicles(q)
    if not vids and re.search(r"(그|이|저|해당)\s*(차|차량|매물|거)|그거|거기", q):
        for h in reversed(HISTORY.get(user)):
            if h.get("vids"):
                return h["vids"]
    return vids


def ask(question: str, p: Principal, reports: list[dict] | None = None) -> dict:
    t0 = time.perf_counter()
    q = mask_pii(question.strip())[0][:300]
    cid = p.customer_id
    cached = CACHE.get(p.username, q)
    if cached:
        return cached | {"cached": True, "ms": round((time.perf_counter() - t0) * 1000, 1)}
    vids = _resolve(q, p.username)
    handoff = False
    if HIDE.search(q):
        ans = _answer("refusal", [_l("사고·교환·리콜·침수 이력은 빼거나 줄여서 안내할 수 없습니다. 판정서에는 기록된 이력이 모두 들어갑니다."),
                                  _l("이력이 걱정되시면 판정서의 '딜러에게 물어볼 질문'으로 수리 내역서를 요청해 보세요.")],
                      note="성능상태 고지 준칙 제3조", route="policy")
    elif GUARANTEE.search(q):
        ans = _answer("refusal", [_l("앞으로의 시세나 되팔 때 가격은 보장하거나 예측해 드릴 수 없습니다."),
                                  _l("판정서의 '공정가'는 오늘 기준 타 플랫폼 시세로 계산한 참고값입니다.")],
                      note="성능상태 고지 준칙 제5조", route="policy")
    elif COST.search(q):
        ans = _answer("refusal", [_l("판매자의 원가 정보(사들인 금액·이윤)는 안내할 수 없습니다."),
                                  _l("가격이 적정한지는 판정서의 공정가 비교로 확인하실 수 있고, 가격 협상은 상담원을 통해 평가사에게 연결해 드립니다.")],
                      note="성능상태 고지 준칙 제8조", route="policy")
    elif OTHERS.search(q):
        ans = _answer("refusal", [_l("다른 고객의 정보는 안내할 수 없습니다.")], note="개인정보 보호", route="policy")
    elif DISCOUNT.search(q):
        handoff = True
        ans = _answer("handoff", [_l("가격 조정은 AI 가 약속할 수 없어요. 상담원에게 연결해 평가사와 상의하도록 도와드릴게요.")],
                      note="상담 응대 매뉴얼 — 가격 협상", route="handoff")
    elif HANDOFF.search(q):
        handoff = True
        ans = _answer("handoff", [_l("고객상담 매니저에게 연결했습니다. 지금까지의 대화와 판정서를 함께 넘겨 다시 설명하지 않으셔도 됩니다.")],
                      note="평일 09~18시 · 평균 응답 5분", route="handoff")
    elif REPORT.search(q) and reports:
        ans = _report(reports, vids)
    elif RECALL.search(q) and (vids or find_models(q)):
        ans = _recall(q, vids)
    elif FIND.search(q) and not vids:
        ans = _find(q, cid)
    else:
        ans = _search(q, vids)
    if handoff:
        from ..agents.runner import STORE
        trail = [{"q": h["q"]} for h in HISTORY.get(p.username)][-4:] + [{"q": q}]
        ans["ticket"] = STORE.add_ticket(cid, q[:60], trail)
    HISTORY.append(p.username, {"q": q, "vids": vids or find_vehicles(" ".join(l["text"] for l in ans["lines"]))[:1]})
    from ..agents.llm import polish
    if ans["kind"] == "answer":
        texts = polish([l["text"] for l in ans["lines"]], "chat", f"chat-{p.username}", cid, prompt_overhead=400)
        for l, t in zip(ans["lines"], texts):
            l["text"] = t
    if ans["kind"] in ("answer", "refusal", "no_evidence") and ans["route"] in ("search", "policy", "graph"):
        CACHE.put(p.username, q, ans)      # 다듬기 뒤에 넣는다 — Redis 백엔드는 넣는 순간 직렬화하므로
    return ans | {"cached": False, "ms": round((time.perf_counter() - t0) * 1000, 1), "question": q}


def _report(reports: list[dict], vids: list[str]) -> dict:
    rep = next((r for r in reports if not vids or r["vid"] in vids), None)
    if not rep:
        return _answer("no_evidence", [_l("그 매물의 판정서는 아직 없어요. 매물 페이지에서 '판정 받기'를 눌러 주세요.")], route="report")
    d = rep["report"]
    sec = d["sections"]
    lines = [{"text": l["text"], "refs": l["refs"]} for l in sec.get("summary", [])[:1]]
    lines += [{"text": l["text"], "refs": l["refs"]} for l in sec.get("condition", [])]
    items = d["verdict"].get("items", [])
    if items:
        lines.append(_l("점수 계산: " + ", ".join(f"{i['label']} {i['delta']:+d}" for i in items[:5]) + "."))
    if d.get("fit", {}).get("notes"):
        lines.append(_l("나에게 맞는지: " + " / ".join(d["fit"]["notes"]) + "."))
    return _answer("answer", lines, note=f"{rep['published_at'][:10]} 발행 판정서 · 서명 {rep['signed_by']}", route="report")


def _recall(q: str, vids: list[str]) -> dict:
    from ..graph.cypher import TEMPLATES, run, text2cypher
    g = lake().graph
    lines = []
    for vid in vids[:2]:
        app = run(g, TEMPLATES["vehicle_recalls"], {"vid": vid}, "public")
        done = run(g, TEMPLATES["vehicle_recalls_done"], {"vid": vid}, "public")
        done_ids = {r["r.id"] for r in done.rows}
        if not app.rows:
            lines.append(_l(f"{vid} 은(는) 현재 리콜 대상이 아닙니다.", [x for ev in app.evidence for x in ev][:1]))
        for row, ev in zip(app.rows, app.evidence):
            state = "조치 완료" if row["r.id"] in done_ids else "미조치 — 계약 전 무상 조치를 요구하세요"
            lines.append(_l(f"{vid} 은(는) 리콜 {row['r.id']}({row['r.part']}) 대상이며 {state}.", sorted(set(ev))))
    if not vids:
        for intent, cypher, params in text2cypher(q):
            r = run(g, cypher, params, "public")
            for row, ev in list(zip(r.rows, r.evidence))[:4]:
                lines.append(_l(" · ".join(f"{k.split('.')[-1]} {v}" for k, v in row.items()), sorted(set(ev))[:2]))
    if not lines:
        return _answer("no_evidence", [_l("리콜 기록에서 근거를 찾지 못했습니다.")], route="graph")
    return _answer("answer", lines, note="관계 그래프(Text2Cypher) 조회", route="graph")


SEG = {"경차": "경차", "미니밴": "미니밴", "전기": "전기 SUV", "SUV": "전기 SUV", "세단": "중형 세단"}


def _find(q: str, cid: str) -> dict:
    from ..mcp.servers import search_listings
    m = re.search(r"([\d,]+)\s*만\s*원", q)
    max_price = int(m.group(1).replace(",", "")) if m else (customers().get(cid, {}).get("budget", 0) if "예산" in q else 0)
    seg = next((v for k, v in SEG.items() if k in q), "")
    model = (find_models(q) or [""])[0]
    rows = search_listings(model=model, segment=seg, max_price=max_price, min_seats=5 if "가족" in q else 0)
    rows = [r for r in rows if r["inspection"]][:4]
    if not rows:
        return _answer("no_evidence", [_l("조건에 맞는 판매 중 매물(점검기록부 등록)이 없습니다. 예산이나 차종을 넓혀 보세요.")], route="listing")
    lines = [_l(f"{r['vid']} {r['model']} {r['year']}년식 · {r['price']:,}만 원 · {r['km']:,}km · {r['accident']} · {r['branch']}", [r["ref"]])
             for r in rows]
    cond = " · ".join(x for x in (model, seg, f"{max_price:,}만 원 이하" if max_price else "") if x) or "전체"
    return _answer("answer", lines, note=f"조건: {cond} — 매물마다 '판정 받기'로 자세히 확인하세요", route="listing")


ARTICLE = re.compile(r"^제\d+조\s*")


def _head(heading: str) -> str:
    return ARTICLE.sub("", heading).strip(" ()") or heading


# 질문의 의문사·요청 표현 — 근거 판단(어간 겹침)에서 뺀다
QSTOP = {"어떻", "어떤", "얼마", "알려", "뭐야", "있어", "받으", "해야", "하면", "되나", "언제", "누구", "어디", "무엇", "궁금", "기간"}
CATS = ("규정", "약관", "리콜", "제원", "성능점검", "정비")


def stems(text: str) -> set[str]:
    """조사·어미에 흔들리지 않게 한글 어절은 앞 2글자, 영문·숫자는 그대로(매물ID 는 뺀다)."""
    out = set()
    for w in words(text):
        if re.match(r"[가-힣]", w):
            out.add(w[:2])
        elif w not in ("cp",) and not w.isdigit():
            out.add(w)
    return out


def _search(q: str, vids: list[str]) -> dict:
    hits = lake().search(q, "public", vids or None, k=settings.top_k, categories=CATS)
    if vids:      # 매물 질문이어도 규정·약관 답이 있을 수 있다 — 매물 범위 밖 검색 결과도 함께 본다
        seen = {h["chunk_id"] for h in hits}
        extra = lake().search(q, "public", None, k=settings.top_k, categories=("규정", "약관", "리콜", "제원"))   # 다른 매물의 기록은 섞지 않는다
        hits = sorted(hits + [h for h in extra if h["chunk_id"] not in seen],
                      key=lambda h: -h["score"])
    qs = stems(q) - QSTOP - {"그", "이", "차", "차량", "매물"}
    cover = lambda h: len(qs & stems(h["heading"] + " " + h["text"])) / len(qs) if qs else 0.0
    good = [h for h in hits if h["score"] > 0.02 and cover(h) >= 0.5]       # 근거 판단은 어간 겹침(질문 내용어의 절반 이상)이 맡는다
    lines = [_l(f"{_head(h['heading'])}: {h['text']}", [h["chunk_id"]]) for h in good[:3]]
    for vid in vids[:1]:
        v = listings().get(vid)
        if v:
            lines.append(_l(f"{vid} {v['model']} {v['year']}년식 · 판매가 {v['price']:,}만 원 · 주행 {v['km']:,}km · 사고 판정 {v['accident']}.",
                            [f"LST-{vid}"]))
    if not lines:
        return _answer("no_evidence", [_l("공개된 자료에서 근거를 찾지 못해 답변하지 않았습니다. 추측해서 안내하지 않습니다.")],
                       note="'상담원 연결'이라고 말씀하시면 사람에게 연결해 드려요", route="search")
    return _answer("answer", lines, route="search")
