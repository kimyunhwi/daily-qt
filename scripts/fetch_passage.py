"""생명의삶 '오늘의 QT' 페이지에서 개역개정 성경 본문만 가져와 암호화해 저장한다.

- 두란노가 쓴 제목, 소제목, 찬송, 묵상 도우미, 기도문은 저장하지 않는다.
- 절 번호가 본문 범위와 맞지 않으면 저장하지 않는다.
- 로그인 없이 공개되는 오늘과 어제 본문만 가져오고, 이미 받은 날짜는 다시 요청하지 않는다.
- 중단하려면 저장소 변수 PASSAGE_SOURCE 를 off 로 바꾼다.
"""
import base64
import datetime as dt
import json
import os
import re
import sys
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

URL = "https://www.duranno.com/qt/view/bible.asp"
DATA = Path(__file__).resolve().parent.parent / "data"
ENC = DATA / "passages.enc.json"
SCHEDULE = DATA / "schedule.json"
ITER = 310_000
KEEP_DAYS = 60
KST = dt.timezone(dt.timedelta(hours=9))
REF = re.compile(r"^([가-힣]+)\s*(\d+)\s*:\s*(\d+)\s*(?:[~\-]\s*(?:(\d+)\s*:\s*)?(\d+))?")


def parse_ref(text):
    m = REF.match(text)
    if not m:
        return None
    book, c1, v1, c2, v2 = m.groups()
    c1, v1 = int(c1), int(v1)
    return {"book": book, "c1": c1, "v1": v1, "c2": int(c2 or c1), "v2": int(v2 or v1)}


def ref_text(r):
    s = f"{r['book']} {r['c1']}:{r['v1']}"
    if r["c2"] != r["c1"]:
        return f"{s}~{r['c2']}:{r['v2']}"
    return s if r["v2"] == r["v1"] else f"{s}~{r['v2']}"


def parse_page(html):
    """페이지에서 본문 범위와 절만 뽑는다. 절은 <th>번호</th><td>본문</td> 으로 되어 있다."""
    soup = BeautifulSoup(html, "html.parser")
    ref = next((r for r in (parse_ref(x.strip()) for x in soup.stripped_strings) if r), None)
    if not ref:
        raise ValueError("공개된 본문이 없습니다")

    verses, chapter, want = [], ref["c1"], ref["v1"]
    for th in soup.find_all("th"):
        td = th.find_next_sibling("td")
        num = th.get_text(strip=True)
        if not td or not num.isdigit():
            continue
        n = int(num)
        if n == 1 and want != 1 and chapter < ref["c2"]:
            chapter, want = chapter + 1, 1
        if n != want:
            raise ValueError(f"{ref_text(ref)}: {chapter}장 {want}절이 빠졌습니다")
        verses.append({"c": chapter, "n": n, "t": " ".join(td.get_text(" ").split())})
        want += 1
        if (chapter, n) == (ref["c2"], ref["v2"]):
            break

    last = verses[-1] if verses else {"c": 0, "n": 0}
    if (last["c"], last["n"]) != (ref["c2"], ref["v2"]) or any(len(v["t"]) < 2 for v in verses):
        raise ValueError(f"{ref_text(ref)}: 절이 빠졌거나 범위가 맞지 않습니다")
    return ref_text(ref), verses


def key_for(code, salt, iterations):
    return PBKDF2HMAC(hashes.SHA256(), 32, salt, iterations).derive(code.encode())


def b64(b):
    return base64.b64encode(b).decode()


def load(code):
    if not ENC.exists():
        return {}
    box = json.loads(ENC.read_text("utf-8"))
    try:
        key = key_for(code, base64.b64decode(box["salt"]), box["iter"])
        raw = AESGCM(key).decrypt(base64.b64decode(box["iv"]), base64.b64decode(box["data"]), None)
        return json.loads(raw)
    except InvalidTag:
        print("모임 코드가 바뀌어 본문을 새로 저장합니다")
        return {}


def save(code, db):
    salt, iv = os.urandom(16), os.urandom(12)
    data = AESGCM(key_for(code, salt, ITER)).encrypt(iv, json.dumps(db, ensure_ascii=False).encode(), None)
    ENC.write_text(json.dumps({"v": 1, "iter": ITER, "salt": b64(salt), "iv": b64(iv), "data": b64(data)}), "utf-8")


def decode(raw):
    for enc in ("utf-8", "cp949"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", "replace")


def fetch(date):
    repo = os.environ.get("GITHUB_REPOSITORY", "local")
    agent = f"DailyQT/0.1 (small church group; +https://github.com/{repo})"
    r = requests.get(URL, params={"qtDate": date}, headers={"User-Agent": agent}, timeout=20)
    r.raise_for_status()
    html = decode(r.content)
    y, m, d = date.split("-")
    if f"{y}.{m}.{d}" not in html:
        raise ValueError("요청한 날짜의 페이지가 아닙니다")
    return parse_page(html)


def main():
    if os.environ.get("PASSAGE_SOURCE", "").strip().lower() == "off":
        print("본문 가져오기가 꺼져 있습니다")
        return 0
    code = os.environ.get("GROUP_CODE", "").strip()
    if len(code) < 10:
        print("GROUP_CODE 를 10자 이상으로 등록해 주세요")
        return 1

    today = dt.datetime.now(KST).date()
    one = os.environ.get("QT_DATE", "").strip()
    dates = [one] if one else [(today - dt.timedelta(days=n)).isoformat() for n in (0, 1)]
    db, schedule = load(code), json.loads(SCHEDULE.read_text("utf-8"))
    changed, failed = False, []
    for date in dates:
        if date in db:
            continue
        try:
            ref, verses = fetch(date)
        except (requests.RequestException, ValueError) as e:
            print(f"{date}: {e}")
            failed.append(date)
            continue
        db[date] = {"ref": ref, "verses": verses}
        schedule[date] = ref
        changed = True
        print(f"{date}: {ref}, {len(verses)}절")
        time.sleep(3)

    if changed:
        oldest = (today - dt.timedelta(days=KEEP_DAYS)).isoformat()
        save(code, {k: v for k, v in sorted(db.items()) if k >= oldest})
        SCHEDULE.write_text(json.dumps(dict(sorted(schedule.items())), ensure_ascii=False, indent=1), "utf-8")
    return 1 if dates[0] in failed else 0


if __name__ == "__main__":
    sys.exit(main())
