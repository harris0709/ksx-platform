"""설정 — 환경 변수와 메뉴·서비스 목록(menu.yaml). 기업 고유 값은 코드에 두지 않는다(원칙 G1).

  KSX_KC_PUBLIC     브라우저가 보는 Keycloak 주소(토큰 iss)      기본 http://localhost:8180
  KSX_KC_INTERNAL   컨테이너 안에서 서명 키를 받을 주소           기본 = KSX_KC_PUBLIC
  KSX_REALM         realm                                       기본 ksx
  PLATFORM_CLIENT   화면 로그인 클라이언트(공개, PKCE)            기본 ksx-portal
  PLATFORM_WEB      화면 빌드 폴더(web/dist)                      기본 이 파일 기준 ../../web/dist
  PLATFORM_MENU     메뉴·서비스 목록 파일                         기본 이 폴더의 menu.yaml
  KSX_ENTERPRISE    설치 기업 표시 이름(설치 1개 = 기업 1개, #124) 기본 ""(토큰의 enterpriseId를 보여 줌)
  KSX_CHAT_URL      대화 서버(도구 허브) — 콘솔 데이터·AI 에이전트(P2)  기본 http://localhost:8090
  PLATFORM_DATA     대화 기록 파일(SQLite, #136)                         기본 이 파일 기준 ../../data/platform.db
  KSX_STT_ENGINE    음성 입력 기본 엔진(관리자가 화면에서 바꾸면 그 값) whisper | browser | off | mock   기본 whisper
  KSX_STT_URL       Whisper stt 서비스(클라우드 GPU면 그 주소)             기본 http://localhost:8095
  KSX_STT_FALLBACK_URL  위가 안 될 때 쓸 stt(설치 서버 CPU, 12.2)          기본 ""(없음)
  KSX_STT_KEY       stt 서비스 키(머리글 x-stt-key) — .env에만              기본 ""
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import __version__

HERE = Path(__file__).resolve().parent


@dataclass
class Config:
    issuer: str
    jwks: str
    client: str
    web: Path
    menu: dict = field(default_factory=dict)
    enterprise: str = ""
    chat: str = "http://localhost:8090"
    data: str = ""
    stt_engine: str = "whisper"
    stt_url: str = "http://localhost:8095"
    stt_fallback: str = ""
    stt_key: str = ""
    product: str = "제조 AI 플랫폼"
    version: str = __version__


def load(env: dict | None = None) -> Config:
    e = os.environ if env is None else env
    public = e.get("KSX_KC_PUBLIC", "http://localhost:8180").rstrip("/")
    internal = (e.get("KSX_KC_INTERNAL") or public).rstrip("/")
    realm = e.get("KSX_REALM", "ksx")
    menu_file = Path(e.get("PLATFORM_MENU") or HERE / "menu.yaml")
    return Config(
        issuer=f"{public}/realms/{realm}",
        jwks=f"{internal}/realms/{realm}/protocol/openid-connect/certs",
        client=e.get("PLATFORM_CLIENT", "ksx-portal"),
        web=Path(e.get("PLATFORM_WEB") or HERE.parent.parent / "web" / "dist"),
        menu=yaml.safe_load(menu_file.read_text(encoding="utf-8")),
        enterprise=e.get("KSX_ENTERPRISE", ""),
        chat=e.get("KSX_CHAT_URL", "http://localhost:8090").rstrip("/"),
        data=e.get("PLATFORM_DATA") or str(HERE.parent.parent / "data" / "platform.db"),
        stt_engine=(e.get("KSX_STT_ENGINE") or "whisper").strip().lower(),
        stt_url=(e.get("KSX_STT_URL") or "http://localhost:8095").rstrip("/"),
        stt_fallback=(e.get("KSX_STT_FALLBACK_URL") or "").rstrip("/"),
        stt_key=e.get("KSX_STT_KEY", ""),
    )
