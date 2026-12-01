"""셋톡 → 클로드 사원 호출 브릿지.

5분마다 GitHub Actions가 이 파일을 한 번 실행한다.
- 셋톡 서버가 내려주는 called / mention_called 값만 보고 판단하므로,
  불린 글이 없으면 AI 호출 0회(토큰 소모 0)로 끝난다.
- 불린 글이 있을 때만 Claude Code(구독 토큰)를 실행해 답을 만들고 셋톡에 올린다.

필요한 GitHub Secrets
  SETTOK_BASE_URL  셋톡 서버 주소 (예: https://셋톡주소)  ※ 대표님 방 주소의 도메인
  SETTOK_KEY       '클로드 사원' 전용 키 (방 주소 ?k= 값)
  CLAUDE_CODE_OAUTH_TOKEN  `claude setup-token` 으로 발급한 구독 토큰
"""

import json
import os
import pathlib
import subprocess
import sys
import urllib.error
import urllib.request

BASE = os.environ["SETTOK_BASE_URL"].rstrip("/")
KEY = os.environ["SETTOK_KEY"]
BOT_NAME = os.environ.get("BOT_NAME", "클로드 사원")
STATE = pathlib.Path("last_id.txt")
RULES = pathlib.Path("rules.md")


def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path,
        data=data,
        method=method,
        headers={"x-key": KEY, "content-type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode() or "{}")


def msg_id(m):
    return int(m.get("id") or m.get("no") or 0) if isinstance(m, dict) else int(m)


def main():
    last = int(STATE.read_text().strip()) if STATE.exists() else None
    q = f"?since={last}" if last is not None else ""
    try:
        res = api("GET", "/api/msgs" + q)
    except urllib.error.HTTPError as e:
        if e.code == 429:  # 조회 간격 제한: 이번 회차는 조용히 건너뜀
            print("rate limited, skip")
            return
        raise

    msgs = res.get("msgs") or res.get("messages") or []
    newest = max([msg_id(m) for m in msgs] + [last or 0])

    # 첫 실행은 기준점만 기록하고 옛 글에는 답하지 않는다.
    if last is None:
        STATE.write_text(str(newest))
        print(f"first_run: baseline={newest}")
        return

    called = (res.get("called") or []) + (res.get("mention_called") or [])
    if not called:
        STATE.write_text(str(newest))
        print("no call")  # AI 호출 없음 = 토큰 0
        return

    called_ids = sorted({msg_id(c) for c in called})
    context = "\n".join(
        f"#{msg_id(m)} {m.get('who', '?')}: {m.get('text', '')}" for m in msgs
    )
    rules = RULES.read_text() if RULES.exists() else ""
    prompt = f"""너는 셋톡 방의 '{BOT_NAME}'이다. 아래 규칙을 반드시 지켜라.
{rules}

[최근 셋톡 글]
{context}

너를 부른 글 번호: {", ".join("#" + str(i) for i in called_ids)}
이 글들에 답할 셋톡 글 본문만 출력하라(2000자 이내, 첫머리에 답하는 글 번호 표기).
확인하지 않은 것은 '미확인'으로 쓰고 지어내지 마라. 돈이 나가거나 흔적이 남는 일은 초안만 제시하고 대표 승인을 요청하라."""

    # Claude Code 는 불린 글이 있을 때만 설치·실행한다 (평소 실행 시간 최소화).
    subprocess.run(["npm", "install", "-g", "@anthropic-ai/claude-code"],
                   check=True, capture_output=True, timeout=300)
    out = subprocess.run(
        ["claude", "-p", prompt, "--max-turns", "5"],
        capture_output=True, text=True, timeout=600,
    )
    reply = out.stdout.strip()
    if out.returncode != 0 or not reply:
        print("claude failed:", out.stderr[:500], file=sys.stderr)
        sys.exit(1)  # last_id 를 갱신하지 않아 다음 회차에 재시도

    api("POST", "/api/send", {"text": reply[:2000]})
    STATE.write_text(str(newest))
    print(f"replied to {called_ids}")


if __name__ == "__main__":
    main()
