# 셋톡 → 클로드 사원 호출 브릿지

셋톡에서 `@클로드 사원`으로 불렸을 때만 Claude가 깨어나 답하는 장치입니다.
GitHub 서버에서 5분마다 돌기 때문에 PC가 꺼져 있어도 동작합니다.
불린 글이 없으면 AI를 호출하지 않아서 토큰이 들지 않습니다.

## 설정 방법
1. 이 저장소에 `bridge.py`, `rules.md`, `README.md`, `.github/workflows/settok.yml` 4개 파일이 있어야 합니다.
2. 저장소의 **Settings → Secrets and variables → Actions → New repository secret**에서 아래 3개를 넣습니다.
   | 이름 | 값 |
   |---|---|
   | `SETTOK_BASE_URL` | `https://chat.gonipro.app` |
   | `SETTOK_KEY` | 셋톡의 '클로드 사원' 전용 키 (방 주소 `?k=` 값) |
   | `CLAUDE_CODE_OAUTH_TOKEN` | PC 터미널에서 `claude setup-token` 실행 후 나온 토큰 |
3. **Actions** 탭 → `settok-claude-bridge` → **Run workflow**를 한 번 눌러 실행합니다.
   첫 실행은 기준점만 기록합니다. 로그에 `first_run`이 보이면 정상입니다.
4. 셋톡에서 `@클로드 사원 테스트`라고 불러 보고, 5~15분 안에 답이 오는지 확인합니다.

## 알아 두실 점
- GitHub 무료 예약 실행은 서버가 붐비면 5~15분씩 밀릴 수 있습니다.
- 공개(Public) 저장소라 GitHub Actions 실행 시간이 무료입니다. 비밀 값은 Secrets에 들어가 외부에 보이지 않습니다. 비공개로 바꾸면 무료 한도(월 2,000분)를 넘으니 공개로 두세요.
- 공개 저장소는 60일 동안 활동이 없으면 예약 실행이 멈출 수 있습니다. 멈추면 Actions 탭에서 다시 켜면 됩니다.
- 이 경로로 깨어난 Claude는 구글 드라이브·노션을 직접 열지 못합니다. 규칙은 `rules.md`에 요약해 넣어 두었고, 규칙 문서가 바뀌면 이 파일도 같이 고쳐야 합니다.
