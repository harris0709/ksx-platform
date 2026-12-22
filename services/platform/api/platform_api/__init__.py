"""제조 AI 플랫폼 콘솔 API — 설정·로그인 사용자·권한별 메뉴·서비스 상태(설계안 3·7절, 결정 #124).

화면(React SPA, web/dist)도 같은 서버가 내보낸다. 토큰 검증은 ksxchat.auth.Verifier를 그대로 쓴다(같은 realm·같은 규칙).
"""
__version__ = "0.1.0"
