# services/platform — 제조 AI 플랫폼 콘솔

React + TypeScript 화면(`web/`)과 Python API(`api/`)를 한 이미지로(포트 8088).

- 설치: `bash install/install.sh` → http://localhost:8088
- 화면 개발: `cd services/platform/web && npm install && npm run dev` (http://localhost:5173)
- 시험: `python tests/coverage/test_platform.py`
- 메뉴·권한·서비스 상태 목록: `api/platform_api/menu.yaml`

자세한 내용: `docs/제조AI플랫폼_개발자가이드.md` · 설계: `docs/제조AI플랫폼_설계안.md`
