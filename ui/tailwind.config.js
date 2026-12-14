/** CARPICK Tailwind 설정 — Streamlit 위에 얹으므로 preflight(전역 리셋)는 끄고, ui/*.py 의 클래스만 생성한다.
 *  빌드: npm run build:css  →  ui/tailwind.css (커밋 대상)
 *  important: "#root" — 유틸리티 앞에 #root 를 붙여 Streamlit 마크다운 기본 스타일(p·h4 여백 등)보다 우선하게 한다.
 *  주의: 클래스 이름은 파이썬 문자열에 '완전한 형태'로 써야 스캔된다(f"bg-{tone}" 같은 조합 금지 — cp_components.TONE 같은 맵을 쓸 것). */
module.exports = {
  content: ["./ui/**/*.py"],
  important: "#root",
  corePlugins: { preflight: false, container: false },
  theme: {
    extend: {
      colors: {
        ink: "#0B1220",
        sub: "#5B6577",
        muted: "#94A0B4",
        line: "#E6E9EF",
        paper: "#F5F6F8",
        cloud: "#EEF1F5",
        asphalt: { DEFAULT: "#0F1623", 2: "#182131", 3: "#243044", 4: "#334055" },
        signal: { DEFAULT: "#FFC72C", dark: "#E8A400", soft: "#FFF6DA", deep: "#7A5200" },
        go: { DEFAULT: "#12B76A", soft: "#E7F8EF", dark: "#067647" },
        caution: { DEFAULT: "#F79009", soft: "#FFF4E5", dark: "#B54708" },
        stop: { DEFAULT: "#F04438", soft: "#FEECEB", dark: "#B42318" },
        cobalt: { DEFAULT: "#2E6BD9", soft: "#EAF1FD", dark: "#1849A9" },
        grape: { DEFAULT: "#7A5AF8", soft: "#F0ECFE", dark: "#5925DC" },
      },
      fontFamily: {
        sans: ['"Pretendard Variable"', "Pretendard", "-apple-system", "system-ui", '"Malgun Gothic"', "sans-serif"],
        display: ['"GmarketSans"', '"Pretendard Variable"', "sans-serif"],
        num: ['"Outfit"', '"Pretendard Variable"', "sans-serif"],
        mono: ['"JetBrains Mono"', "ui-monospace", "Consolas", "monospace"],
      },
      boxShadow: {
        soft: "0 1px 2px rgba(11,18,32,.04), 0 4px 16px rgba(11,18,32,.06)",
        lift: "0 22px 48px -18px rgba(11,18,32,.35)",
        glow: "0 0 0 1px rgba(255,199,44,.35), 0 18px 50px -12px rgba(255,199,44,.35)",
      },
      maxWidth: { site: "1280px" },
    },
  },
};
