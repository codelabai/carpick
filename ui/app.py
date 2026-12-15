"""CARPICK 화면. (Day020 Streamlit, Day107 클라이언트, Day008 SSE 수신, Day009·010 OAuth/OIDC 클라이언트)

실행: streamlit run ui/app.py
인가 서버(:8051)·API(:8050)·제휴사 A2A 에이전트 2곳(:8052·:8053)이 없으면 boot_api() 가 자식 프로세스로 띄운다(Streamlit Cloud 대응).

화면은 로그인한 사람의 역할로 갈린다 — 상용 중고차 플랫폼처럼.
- 비로그인(cp_public): 랜딩(나이트 쇼룸 히어로 + 시연 계정 로그인 · 검차 라인 4단계 · 판정서 미리보기 · 차급 · 신뢰 · AI 가드레일 · 푸터)
- 고객(cp_customer): 중고차 커머스(내차사기 · 매물 상세와 판정 받기 · 내 판정서와 가계약 · 찜·비교 · 물어보기 · 내 정보)
- 임직원(cp_staff): '검차 라인' 콘솔 — 인증 평가사(서명) · 품질감사(2차·감사 로그) · 고객상담(상담 연결) · 운영(추적·Gateway·A2A·거래·비용·품질·Lake)
디자인: Tailwind 유틸리티(ui/tailwind.css, `npm run build:css` 로 생성) + theme.css(위젯·테마 장식) · Pretendard·G마켓 산스(눈누) · Outfit·JetBrains Mono(구글 폰트)
· Font Awesome · Unsplash.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import httpx
import streamlit as st
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
sys.path.insert(0, str(ROOT))
sys.path.append(str(Path(__file__).resolve().parent))   # 뒤에 붙여야 ui/app.py 가 app 패키지를 가리지 않는다

st.set_page_config(page_title="CARPICK · 사기 전에, 판정부터", page_icon=str(ROOT / "ui" / "assets" / "favicon.png"), layout="wide")

from cp_client import API, AS_URL, CAPITAL_URL, INSURANCE_URL, init_state, ss  # noqa: E402
from cp_components import load_assets  # noqa: E402
from app.buildsig import code_hash  # noqa: E402

load_assets()


@st.cache_resource(show_spinner="검차 라인 서버를 준비하는 중… (처음 한 번만, 약 20초)")
def boot_api(mine: str) -> str:
    """인가 서버·제휴사 2곳·API 가 없으면 uvicorn 자식 프로세스로 띄운다. /health 의 코드 해시가 같을 때만 기존 서버를 쓴다.

    코드 해시(mine)를 캐시 키로 받는다 — Streamlit Cloud 는 푸시를 받으면 프로세스를 재시작하지 않고 화면만 다시 그려서,
    인자 없이 캐시하면 app/ 이 바뀌어도 옛 API 가 계속 돈다.
    """
    import signal
    import subprocess
    import time
    from urllib.parse import urlparse

    url = urlparse(API)
    if url.hostname not in ("localhost", "127.0.0.1") or os.getenv("CAR_NO_SPAWN"):
        return "external"

    def build_of(u: str) -> str | None:
        try:
            r = httpx.get(f"{u}/health", timeout=1.5).json()
            return r.get("build", "partner" if "partner" in r else None)
        except (httpx.HTTPError, ValueError):
            return None

    def kill_port(port: int) -> None:
        if os.name == "nt":
            out = subprocess.run(["netstat", "-ano"], capture_output=True, text=True).stdout
            for line in out.splitlines():
                if f":{port} " in line and "LISTENING" in line:
                    subprocess.run(["taskkill", "/PID", line.split()[-1], "/F", "/T"], capture_output=True)
            return
        inodes = set()
        for proto in ("/proc/net/tcp", "/proc/net/tcp6"):
            try:
                for line in Path(proto).read_text().splitlines()[1:]:
                    p = line.split()
                    if p[3] == "0A" and int(p[1].split(":")[1], 16) == port:
                        inodes.add(f"socket:[{p[9]}]")
            except OSError:
                pass
        for proc in Path("/proc").iterdir():
            if proc.name.isdigit():
                try:
                    if any(os.readlink(fd) in inodes for fd in (proc / "fd").iterdir()):
                        os.kill(int(proc.name), signal.SIGTERM)
                except OSError:
                    continue

    targets = [("app.security.aserver:app", AS_URL), ("app.a2a.partners:capital_app", CAPITAL_URL),
               ("app.a2a.partners:insurance_app", INSURANCE_URL), ("app.main:app", API)]
    builds = {u: build_of(u) for _, u in targets}
    if builds[API] == mine and builds[AS_URL] == mine and builds[CAPITAL_URL] and builds[INSURANCE_URL]:
        return "already-running"
    for u, b in builds.items():
        if b is not None:
            kill_port(urlparse(u).port)
    time.sleep(1.0)
    env = dict(os.environ)
    try:
        for key, val in st.secrets.items():
            if key not in env and isinstance(val, (str, int, float, bool)) and str(val):
                env[key] = str(val)
    except Exception:
        pass
    env["API_PORT"] = str(url.port)
    log = open(ROOT / ".api_boot.log", "ab")
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    for target, u in targets:
        subprocess.Popen([sys.executable, "-m", "uvicorn", target, "--host", "127.0.0.1", "--port", str(urlparse(u).port)],
                         cwd=str(ROOT), stdout=log, stderr=log, creationflags=flags, env=env)
    for _ in range(360):
        if build_of(API) == mine and build_of(AS_URL) == mine and build_of(CAPITAL_URL) and build_of(INSURANCE_URL):
            return "spawned"
        time.sleep(0.25)
    return "failed"


BOOT = boot_api(code_hash(ROOT))
init_state()

if not ss.token:
    import cp_public
    if st.query_params.get("entry") == "desk":   # 임직원 출입 화면은 입구(주소)가 따로다
        cp_public.desk_login()
    else:
        cp_public.landing()
elif ss.user["role"] == "customer":
    import cp_customer
    cp_customer.customer_view()
else:
    import cp_staff
    cp_staff.staff_view()
