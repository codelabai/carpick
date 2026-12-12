"""도메인 규칙 — 사용자·지점 관계·문서 분류·차종 마스터. (Day033 권한, Day093 요구사항, Day102 역할 분리)

권한은 세 겹이다.
1) 문서 분류(Knowledge Lake): public(고객 공개) < internal(사내) < restricted(제한: 원가·상담 기록·감사)
   - 고객·문의 챗은 public 만. 판정 에이전트는 internal 까지(감가 기준을 써야 하므로) — 원가는 절대 못 본다
   - 평가사·상담원·운영은 internal, 품질감사는 restricted 까지
2) 관계: 평가사는 자기 지점 매물의 판정만 서명한다(지점 배정은 데이터가 정한다). 고객은 자기 판정·자기 정보만.
3) Tool scope(Gateway): 에이전트 토큰은 위임받은 scope 만. 발행(commerce:publish)·결제(commerce:deal)는 사람 승인 토큰에만 실린다.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache

from .config import settings

CLASS_RANK = {"public": 0, "internal": 1, "restricted": 2}
CLASS_LABEL = {"public": "고객 공개", "internal": "사내", "restricted": "제한"}
ROLE_LABEL = {"customer": "고객", "appraiser": "인증 평가사", "auditor": "품질감사", "counselor": "고객상담", "ops": "플랫폼 운영",
              "service": "판정 작업자"}


@dataclass(frozen=True)
class Principal:
    username: str
    name: str
    role: str                     # customer / appraiser / auditor / counselor / ops / service
    customer_id: str = ""         # 고객 계정만
    scope: frozenset = field(default_factory=frozenset)

    @property
    def max_class(self) -> str:
        return {"customer": "public", "service": "public", "appraiser": "internal", "counselor": "internal",
                "ops": "internal"}.get(self.role, "restricted")

    def can_read_class(self, cls: str) -> bool:
        return CLASS_RANK[cls] <= CLASS_RANK[self.max_class]

    @property
    def is_staff(self) -> bool:
        return self.role not in ("customer", "service")


@lru_cache(maxsize=4)
def _load(data_dir: str) -> dict:
    from pathlib import Path
    root = Path(data_dir)
    return {"manifest": json.loads((root / "manifest.json").read_text(encoding="utf-8")),
            "profiles": json.loads((root / "raw" / "customers" / "profiles.json").read_text(encoding="utf-8")),
            "requests": json.loads((root / "raw" / "customers" / "requests.json").read_text(encoding="utf-8")),
            "listings": {r["vid"]: r for r in json.loads((root / "raw" / "listings" / "listings.json").read_text(encoding="utf-8"))}}


def data() -> dict:
    return _load(str(settings.data_dir))


def models() -> dict[str, dict]:
    return data()["manifest"]["models"]


def listings() -> dict[str, dict]:
    return data()["listings"]


def customers() -> dict[str, dict]:
    return data()["profiles"]


def branch_appraiser(branch: str) -> str:
    return data()["manifest"]["branches"].get(branch, "")


def appraiser_of(vid: str) -> str:
    """매물의 담당 인증 평가사 — 매물 지점 배정(데이터)이 관계의 원천이다."""
    v = listings().get(vid)
    return branch_appraiser(v["branch"]) if v else ""


def can_sign(p: Principal, vid: str) -> bool:
    return p.role == "appraiser" and appraiser_of(vid) == p.username


def can_view_run(p: Principal, run: dict) -> bool:
    if p.role == "customer":
        return run["customer_id"] == p.customer_id
    if p.role == "appraiser":
        return appraiser_of(run["vid"]) == p.username
    return p.role in ("auditor", "counselor", "ops")


# ---------------------------------------------------------------- 차종·식별자 (carpick-rag 도메인 마스터)
MODEL_ALIASES = {
    "한결 아리아": ("한결자동차", ["아리아", "한결아리아"]),
    "다온 스텔라EV": ("다온모터스", ["스텔라EV", "스텔라 EV", "스텔라", "다온스텔라EV"]),
    "새솔 라온": ("새솔자동차", ["라온", "새솔라온"]),
    "한결 미르": ("한결자동차", ["미르", "한결미르"]),
}
MODELS = MODEL_ALIASES   # carpick-rag graph 모듈 호환 이름
PARTS = ["연료펌프", "타이밍 체인", "브레이크 호스", "고전압 배터리", "충전제어모듈", "감속기", "에어백 인플레이터", "조향 기어박스", "매연저감장치"]
VEHICLE_RE = re.compile(r"CP-\d{4}")
RECALL_RE = re.compile(r"RC-\d{4}-\d{3}")


def find_models(text: str) -> list[str]:
    """글에 나온 차종을 정규 이름으로(긴 별칭부터 맞춰 '스텔라EV'가 '스텔라'보다 먼저 잡히게)."""
    found = []
    pairs = sorted(((a, name) for name, (_, al) in MODEL_ALIASES.items() for a in [name, *al]), key=lambda x: -len(x[0]))
    for alias, name in pairs:
        if alias in text and name not in found:
            found.append(name)
    return found


def find_parts(text: str) -> list[str]:
    squeezed = text.replace(" ", "")
    return [p for p in PARTS if p.replace(" ", "") in squeezed]


def find_vehicles(text: str) -> list[str]:
    return list(dict.fromkeys(VEHICLE_RE.findall(text.upper())))


def find_recalls(text: str) -> list[str]:
    return list(dict.fromkeys(RECALL_RE.findall(text.upper())))


def josa(word: str, pair: tuple[str, str] = ("은", "는")) -> str:
    """받침이 있으면 앞 조사(은·이·을), 없으면 뒤 조사(는·가·를)."""
    ch = word[-1]
    if "가" <= ch <= "힣":
        return pair[0] if (ord(ch) - 0xAC00) % 28 else pair[1]
    return pair[0] if ch in "013678" else pair[1]          # 숫자는 읽는 소리(영·일·삼·육·칠·팔)로


def won(manwon: float) -> str:
    return f"{manwon:,.0f}만 원"
