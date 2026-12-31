"""생명의삶과 매일성경의 '오늘' 페이지에서 개역개정 성경 본문만 가져와 암호화해 저장한다.

- 두란노와 성서유니온이 쓴 제목, 소제목, 찬송, 해설, 기도문은 저장하지 않는다.
- 절 번호가 본문 범위와 맞지 않으면 저장하지 않는다.
- 로그인 없이 공개되는 본문만 가져오고(생명의삶은 오늘과 어제, 매일성경은 오늘), 이미 받은 날짜는 다시 요청하지 않는다.
- 중단하려면 저장소 변수 PASSAGE_SOURCE 를 off 로 바꾼다. life 나 daily 로 바꾸면 그쪽만 가져온다.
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
DAILY_URL = "https://sum.su.or.kr:8888/bible/today"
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

    pairs = []
    for th in soup.find_all("th"):
        td = th.find_next_sibling("td")
        if td:
            pairs.append((th.get_text(strip=True), td.get_text(" ")))
    return ref_text(ref), check_verses(ref, pairs)


def parse_daily(html, date):
    """매일성경 페이지에서 본문 범위와 절만 뽑는다. 절은 #body_list 의 .num 과 .info 로 되어 있다."""
    soup = BeautifulSoup(html, "html.parser")
    text = lambda s: " ".join(e.get_text(" ").split()) if (e := soup.select_one(s)) else ""
    if date.replace("-", ".") not in text("#dailybible_info"):
        raise ValueError("오늘 날짜의 페이지가 아닙니다")
    if text("#bible_category a.on") != "개역개정":
        raise ValueError("개역개정 본문이 아닙니다")
    ref = parse_ref(re.sub(r"^본문\s*:\s*|\([^)]*\)", "", text("#bibleinfo_box")))
    if not ref:
        raise ValueError("공개된 본문이 없습니다")
    pairs = []
    for li in soup.select("#body_list > li"):
        num, info = li.select_one(".num"), li.select_one(".info")
        if num and info:
            pairs.append((num.get_text(strip=True), info.get_text(" ")))
    return ref_text(ref), check_verses(ref, pairs)


def check_verses(ref, pairs):
    """절이 처음부터 끝까지 빠짐없이 이어지는지 확인한다."""
    verses, chapter, want = [], ref["c1"], ref["v1"]
    for num, text in pairs:
        if not num.isdigit():
            continue
        n = int(num)
        if n == 1 and want != 1 and chapter < ref["c2"]:
            chapter, want = chapter + 1, 1
        if n != want:
            raise ValueError(f"{ref_text(ref)}: {chapter}장 {want}절이 빠졌습니다")
        verses.append({"c": chapter, "n": n, "t": " ".join(text.split())})
        want += 1
        if (chapter, n) == (ref["c2"], ref["v2"]):
            break

    last = verses[-1] if verses else {"c": 0, "n": 0}
    if (last["c"], last["n"]) != (ref["c2"], ref["v2"]) or any(len(v["t"]) < 2 for v in verses):
        raise ValueError(f"{ref_text(ref)}: 절이 빠졌거나 범위가 맞지 않습니다")
    return verses


def key_for(code, salt, iterations):
    return PBKDF2HMAC(hashes.SHA256(), 32, salt, iterations).derive(code.encode())


def b64(b):
    return base64.b64encode(b).decode()


def load(code, enc):
    if not enc.exists():
        return {}
    box = json.loads(enc.read_text("utf-8"))
    try:
        key = key_for(code, base64.b64decode(box["salt"]), box["iter"])
        raw = AESGCM(key).decrypt(base64.b64decode(box["iv"]), base64.b64decode(box["data"]), None)
        return json.loads(raw)
    except InvalidTag:
        print("모임 코드가 바뀌어 본문을 새로 저장합니다")
        return {}


def save(code, db, enc):
    salt, iv = os.urandom(16), os.urandom(12)
    data = AESGCM(key_for(code, salt, ITER)).encrypt(iv, json.dumps(db, ensure_ascii=False).encode(), None)
    enc.write_text(json.dumps({"v": 1, "iter": ITER, "salt": b64(salt), "iv": b64(iv), "data": b64(data)}), "utf-8")


def decode(raw):
    for enc in ("utf-8", "cp949"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", "replace")


def download(url, **params):
    repo = os.environ.get("GITHUB_REPOSITORY", "local")
    agent = f"DailyQT/0.1 (small church group; +https://github.com/{repo})"
    r = requests.get(url, params=params, headers={"User-Agent": agent}, timeout=20)
    r.raise_for_status()
    return decode(r.content)


def fetch_life(date):
    html = download(URL, qtDate=date)
    y, m, d = date.split("-")
    if f"{y}.{m}.{d}" not in html:
        raise ValueError("요청한 날짜의 페이지가 아닙니다")
    return parse_page(html)


def fetch_daily(date):
    return parse_daily(download(DAILY_URL), date)


# 이름: (저장 폴더, 가져오는 함수, 며칠 전까지 받는지)
SOURCES = {"life": (DATA, fetch_life, (0, 1)), "daily": (DATA / "daily", fetch_daily, (0,))}


def update(name, code, today, one):
    """본문을 받아 저장한다. 오늘(또는 지정한 날짜) 본문을 받지 못하면 False."""
    folder, fetch, days = SOURCES[name]
    enc, plan = folder / "passages.enc.json", folder / "schedule.json"
    allowed = [(today - dt.timedelta(days=n)).isoformat() for n in days]
    dates = ([one] if name == "life" or one in allowed else []) if one else allowed
    db, schedule = load(code, enc), json.loads(plan.read_text("utf-8"))
    changed, failed = False, []
    for date in dates:
        if date in db:
            continue
        try:
            ref, verses = fetch(date)
        except (requests.RequestException, ValueError) as e:
            print(f"{name} {date}: {e}")
            failed.append(date)
            continue
        db[date] = {"ref": ref, "verses": verses}
        schedule[date] = ref
        changed = True
        print(f"{name} {date}: {ref}, {len(verses)}절")
        time.sleep(3)

    if changed:
        oldest = (today - dt.timedelta(days=KEEP_DAYS)).isoformat()
        save(code, {k: v for k, v in sorted(db.items()) if k >= oldest}, enc)
        plan.write_text(json.dumps(dict(sorted(schedule.items())), ensure_ascii=False, indent=1), "utf-8")
    return not (dates and dates[0] in failed)


def main():
    source = os.environ.get("PASSAGE_SOURCE", "").strip().lower()
    if source == "off":
        print("본문 가져오기가 꺼져 있습니다")
        return 0
    code = os.environ.get("GROUP_CODE", "").strip()
    if len(code) < 10:
        print("GROUP_CODE 를 10자 이상으로 등록해 주세요")
        return 1

    today = dt.datetime.now(KST).date()
    one = os.environ.get("QT_DATE", "").strip()
    names = [source] if source in SOURCES else list(SOURCES)
    results = [update(name, code, today, one) for name in names]
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
