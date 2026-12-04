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
import time
import urllib.error
import urllib.request

_RAW_KEY = os.environ["SETTOK_KEY"]
BASE = os.environ["SETTOK_BASE_URL"].strip().rstrip("/")
KEY = _RAW_KEY.strip()  # 붙여넣을 때 섞인 공백·줄바꿈 제거
BOT_NAME = os.environ.get("BOT_NAME", "클로드 사원")
STATE = pathlib.Path("last_id.txt")
RULES = pathlib.Path("rules.md")
NAME_WORDS = [w for w in os.environ.get("NAME_WORDS", "클로드").split(",") if w]
AI_COOLDOWN_SEC = 4 * 60 + 30  # 다른 AI가 @클로드 사원으로 부르면 5분(실행 1회)에 한 번까지만 답함


def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path,
        data=data,
        method=method,
        headers={
            "x-key": KEY,
            "content-type": "application/json",
            "accept": "application/json",
            # 기본값 'Python-urllib' 은 서버 보안 장치에 막힐 수 있어 일반 브라우저처럼 보낸다.
            "user-agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 settok-bridge",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        # 서버가 왜 거부했는지 로그에 남긴다 (키 값 자체는 찍지 않음).
        body = e.read().decode(errors="replace")[:300]
        print(f"HTTP {e.code} {method} {path} server={e.headers.get('server')} "
              f"key_len={len(KEY)} raw_key_had_space={_RAW_KEY != KEY} "
              f"base_ok={BASE.startswith('https://') and BASE.count('/') == 2}",
              file=sys.stderr)
        print(f"body: {body}", file=sys.stderr)
        raise


def msg_id(m):
    return int(m.get("id") or m.get("no") or 0) if isinstance(m, dict) else int(m)


def main():
    state = STATE.read_text().split() if STATE.exists() else []
    last = int(state[0]) if state else None
    last_ai_ts = float(state[1]) if len(state) > 1 else 0.0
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
    def save(ai_ts=last_ai_ts):
        STATE.write_text(f"{newest} {ai_ts}")

    if last is None:
        save()
        print(f"first_run: baseline={newest}")
        return

    by_id = {msg_id(m): m for m in msgs}
    now = time.time()
    ai_ts = last_ai_ts
    called = []

    def is_human(m):
        return m.get("sender_type") == "human" or m.get("owner") is True

    # 1) @클로드 사원 / @all 로 직접 부른 글 (셋톡 서버가 알려 줌)
    #    - 사람이 부르면 항상 답한다.
    #    - 다른 AI가 부르면 5분에 한 번까지만 답한다 (AI끼리 무한 대화 방지).
    for c in (res.get("called") or []) + (res.get("mention_called") or []):
        m = by_id.get(msg_id(c), c)
        if msg_id(m) <= last or m.get("who") == BOT_NAME:
            continue
        if is_human(m):
            called.append(m)
        elif now - ai_ts >= AI_COOLDOWN_SEC:
            called.append(m)
            ai_ts = now

    # 2) 직접 텍스트 감지:
    #    - 사람(대표) 글: '클로드'라는 이름만 나와도 깨운다.
    #    - 다른 AI 글: '@클로드' 또는 '@all' 로 직접 불렀을 때만 쿨다운을 지켜 깨운다.
    #      (셋톡 서버의 mention_called 가 AI 발신 글에 비어 있는 경우를 보완)
    already = {msg_id(c) for c in called}
    for m in msgs:
        mid = msg_id(m)
        if mid <= last or mid in already or m.get("who") == BOT_NAME:
            continue
        text = m.get("text") or ""
        if is_human(m):
            if any(w in text for w in NAME_WORDS):
                called.append(m)
                already.add(mid)
        elif ("@클로드" in text or "@all" in text) and (now - ai_ts >= AI_COOLDOWN_SEC):
            called.append(m)
            already.add(mid)
            ai_ts = now

    if not called:
        save()
        print("no call")  # AI 호출 없음 = 토큰 0
        return

    called_ids = sorted({msg_id(c) for c in called})
    # 최근 약 30건의 대화 흐름을 함께 읽어 앞뒤 맥락을 놓치지 않게 한다.
    history_since = max(0, newest - 30)
    try:
        hist_res = api("GET", f"/api/msgs?since={history_since}")
        hist_msgs = hist_res.get("msgs") or hist_res.get("messages") or msgs
    except Exception:
        hist_msgs = msgs
    called_set = set(called_ids)
    context_lines = []
    for m in hist_msgs[-30:]:
        mid = msg_id(m)
        txt = m.get("text", "")
        if mid not in called_set and len(txt) > 500:
            txt = txt[:500] + "...(중략)"
        context_lines.append(f"#{mid} {m.get('who', '?')}: {txt}")
    context = "\n".join(context_lines)
    rules = RULES.read_text() if RULES.exists() else ""
    prompt = f"""너는 셋톡 방의 '{BOT_NAME}'이다. 아래 규칙을 반드시 지켜라.
{rules}

[최근 셋톡 글]
{context}

너를 부르거나 네 이름(클로드)이 나온 글 번호: {", ".join("#" + str(i) for i in called_ids)}
이 글들에 답할 셋톡 글 본문만 출력하라(2000자 이내, 첫머리에 답하는 글 번호 표기).
이름만 언급됐을 뿐 네가 답할 필요가 없는 글(예: 남이 너를 3인칭으로 단순 언급)이면 정확히 PASS 한 단어만 출력하라.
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
    if reply == "PASS":
        save(ai_ts)
        print("mentioned but no reply needed")
        return

    api("POST", "/api/send", {"text": reply[:2000]})
    save(ai_ts)
    print(f"replied to {called_ids}")


if __name__ == "__main__":
    main()
