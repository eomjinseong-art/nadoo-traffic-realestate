#!/usr/bin/env python3
"""나두 신호등 파이프라인: RSS(+선택 YouTube API 검색) → 자막/영상/메타 → Gemini 판정 → data/ 저장 → site/ 생성.

환경변수: GEMINI_API_KEY(필수), YOUTUBE_API_KEY(선택), GEMINI_MODEL(선택), MAX_ITEMS(선택, 이번 실행 상한 덮어쓰기)
"""
import concurrent.futures as cf
import datetime as dt
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "config/topic.json").read_text(encoding="utf-8"))
LIM = CFG["limits"]
DATA = ROOT / "data"
ITEMS_F = DATA / "items.json"
STATE_F = DATA / "state.json"
MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36", "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8"}
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015", "media": "http://search.yahoo.com/mrss/"}
NOW = dt.datetime.now(dt.timezone.utc)
KST = dt.timezone(dt.timedelta(hours=9))
TODAY = NOW.astimezone(KST).strftime("%Y-%m-%d")


def log(*a):
    print(*a, flush=True)


def http(url, data=None, headers=None, timeout=30):
    h = dict(UA)
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "ignore")


def load(p, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def save(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(p)


# ---------- 수집 ----------
def rss(ch):
    try:
        x = http(f"https://www.youtube.com/feeds/videos.xml?channel_id={ch['id']}", timeout=20)
        root = ET.fromstring(x)
    except Exception as e:
        return [], f"{ch['name']}: {type(e).__name__}"
    out = []
    for e in root.findall("a:entry", NS):
        vid = e.findtext("yt:videoId", namespaces=NS)
        link = e.find("a:link", NS)
        href = link.get("href") if link is not None else ""
        g = e.find("media:group", NS)
        stats = g.find("media:community/media:statistics", NS) if g is not None else None
        out.append({
            "id": vid,
            "title": e.findtext("a:title", namespaces=NS) or "",
            "channel": ch["name"],
            "channelId": ch["id"],
            "lang": ch.get("lang", "ko"),
            "published": e.findtext("a:published", namespaces=NS),
            "views": int(stats.get("views", "0")) if stats is not None else 0,
            "desc": (g.findtext("media:description", namespaces=NS) if g is not None else "") or "",
            "shorts": "/shorts/" in href,
        })
    return out, None


def api_search(key):
    """선택: YouTube Data API 검색(쿼리당 100 유닛) + videos.list(1 유닛)."""
    found = {}
    after = (NOW - dt.timedelta(hours=LIM["lookbackHours"])).strftime("%Y-%m-%dT%H:%M:%SZ")
    for q in CFG.get("searchQueries", []):
        try:
            u = "https://www.googleapis.com/youtube/v3/search?" + urllib.parse.urlencode({"part": "snippet", "type": "video", "q": q, "maxResults": 15, "order": "viewCount", "publishedAfter": after, "videoDuration": "medium", "key": key})
            for it in json.loads(http(u)).get("items", []):
                s = it["snippet"]
                found[it["id"]["videoId"]] = {"id": it["id"]["videoId"], "title": html.unescape(s["title"]), "channel": html.unescape(s["channelTitle"]), "channelId": s["channelId"], "lang": "ko" if re.search("[가-힣]", q) else "en", "published": s["publishedAt"], "views": 0, "desc": s.get("description", ""), "shorts": False}
        except Exception as e:
            log("search fail", q, type(e).__name__)
    ids = list(found)
    for i in range(0, len(ids), 50):
        try:
            u = "https://www.googleapis.com/youtube/v3/videos?" + urllib.parse.urlencode({"part": "statistics", "id": ",".join(ids[i:i + 50]), "key": key})
            for it in json.loads(http(u)).get("items", []):
                found[it["id"]]["views"] = int(it["statistics"].get("viewCount", 0))
        except Exception as e:
            log("videos.list fail", type(e).__name__)
    return list(found.values())


def watch_info(vid):
    """watch 페이지에서 길이·전체 설명·라이브 여부."""
    try:
        h = http(f"https://www.youtube.com/watch?v={vid}&hl=ko", timeout=25)
    except Exception:
        return {}
    info = {}
    m = re.search(r'"lengthSeconds":"(\d+)"', h)
    if m:
        info["duration"] = int(m.group(1))
    m = re.search(r'"shortDescription":"((?:[^"\\]|\\.)*)"', h)
    if m:
        try:
            info["desc"] = json.loads(f'"{m.group(1)}"')
        except Exception:
            pass
    info["live"] = '"isLiveContent":true' in h and '"isLive":true' in h or '"isUpcoming":true' in h
    return info


# ---------- 자막 ----------
def transcript(vid, lang):
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except ImportError:
        return None, "no-lib"
    try:
        api = YouTubeTranscriptApi()
        tl = api.list(vid)
        prefs = ["ko", "en"] if lang == "ko" else ["en", "ko"]
        try:
            t = tl.find_transcript(prefs)
        except Exception:
            t = next(iter(tl))
        snippets = t.fetch().snippets
        parts = []
        for s in snippets:
            m, sec = divmod(int(s.start), 60)
            parts.append(f"[{m}:{sec:02d}] {s.text}")
        txt = " ".join(parts)
        return txt[: LIM["transcriptMaxChars"]], None
    except Exception as e:
        return None, type(e).__name__


# ---------- Gemini ----------
SECTIONS = [x["label"] for x in CFG["sections"]]
SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "light": {"type": "STRING", "enum": ["green", "yellow", "red"]},
        "reason": {"type": "STRING"},
        "headline": {"type": "STRING"},
        "lead": {"type": "STRING"},
        "body": {"type": "ARRAY", "items": {"type": "STRING"}},
        "section": {"type": "STRING", "enum": SECTIONS},
        "tags": {"type": "ARRAY", "items": {"type": "STRING"}},
        "slug": {"type": "STRING"},
    },
    "required": ["light", "reason", "headline", "lead", "body", "section", "tags", "slug"],
}
BRIEF_SCHEMA = {
    "type": "OBJECT",
    "properties": {"headline": {"type": "STRING"}, "lead": {"type": "STRING"}, "body": {"type": "ARRAY", "items": {"type": "STRING"}}},
    "required": ["headline", "lead", "body"],
}


def prompt(it, mode):
    src = {"transcript": "영상 자막([분:초] 표시)", "video": "영상 자체(앞부분 일부)", "meta": "제목과 설명만(자막 없음)", "summary": "기존 요약 메모(영상 요약본)"}[mode]
    return "\n".join([
        f"너는 {CFG['outletKind']}의 기자야. 유튜브 영상 내용을 한국어 뉴스 기사로 다시 써.",
        f"주제: {CFG['promptTopic']}. 입력: {src}.",
        "문체는 자연스러운 기사체(~했다, ~이다). 입력이 영어여도 한국어로.",
        "영상 속 문장을 그대로 옮기지 말고 네 말로 풀어 써(따옴표 인용은 짧은 어구 하나까지만). 입력에 없는 내용·수치·이름은 절대 지어내지 마.",
        f"headline: 40자 안팎 기사 제목. {CFG.get('headlineRule', '핵심 대상 포함')}, 낚시·과장 금지.",
        "lead: 핵심을 담은 한 문장(90자 이내).",
        "body: 짧은 문단 3~4개, 문단마다 2~3문장. 숫자·가격·제원·이름은 살려.",
        f"section: {'/'.join(SECTIONS)} 중 하나.",
        f"tags: 기사에 나오는 {CFG['tagLabel']} 1~4개 ({CFG['tagHint']}). 없으면 브랜드 하나.",
        f"slug: 영문 소문자 kebab-case 3~6단어, 핵심 대상 포함(예: {CFG.get('slugExample', 'topic-news-summary')}), ASCII만.",
        "light 판정 기준(신호등 for YouTube와 동일):",
        f"- green = 볼 만함: 영상을 직접 볼 가치가 있음 ({CFG['verdictGreen']}).",
        "- yellow = 요약으로 충분: 정보는 있지만 이 기사로 충분하거나, 군더더기·잡담이 섞임.",
        f"- red = 건너뛰어도 됨: {CFG['verdictRed']}.",
        *CFG.get("promptExtra", []),
        "reason: 판정 이유 한 줄(40자 안팎).",
        "출처 표기·면책 문구는 쓰지 마(사이트가 따로 붙임)." + (" 제목·설명만으로는 확신하기 어려우니 보수적으로 쓰고, 정보가 부족하면 yellow로." if mode == "meta" else ""),
        "",
        f"제목: {it['title']}",
        f"채널: {it['channel']}",
    ])


def gemini(parts, key, retries=4, schema=None):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    body = {"contents": [{"parts": parts}], "generationConfig": {"responseMimeType": "application/json", "responseSchema": schema or SCHEMA, "temperature": 0.3, "mediaResolution": "MEDIA_RESOLUTION_LOW"}}
    delay = 15
    for a in range(retries):
        try:
            raw = http(url, data=json.dumps(body).encode(), headers={"content-type": "application/json", "x-goog-api-key": key}, timeout=240)
            d = json.loads(raw)
            txt = d["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(txt), None
        except urllib.error.HTTPError as e:
            code = e.code
            msg = e.read()[:300].decode("utf-8", "ignore")
            if code in (429, 500, 503) and a < retries - 1:
                time.sleep(delay)
                delay *= 2
                continue
            return None, f"HTTP {code} {msg[:120]}"
        except Exception as e:
            if a < retries - 1:
                time.sleep(5)
                continue
            return None, type(e).__name__
    return None, "retries"


def slugify(t):
    t = re.sub(r"[^a-z0-9]+", "-", str(t).lower()).strip("-")
    return "-".join(t.split("-")[:7])[:60].strip("-")


def clean(res, it=None):
    """Gemini 응답 → 기사 필드. 기사 형식이 비어 있으면 None."""
    light = res.get("light") if res.get("light") in ("green", "yellow", "red") else "yellow"
    body = [str(p).strip()[:420] for p in res.get("body", []) if str(p).strip()][:4]
    head = str(res.get("headline", "")).strip()[:90]
    lead = str(res.get("lead", "")).strip()[:180]
    if not head or not lead or len(body) < 2:
        return None
    tags = []
    for t in res.get("tags", []):
        t = str(t).strip().lstrip("#")
        if t and t not in tags:
            tags.append(t[:30])
    sec = res.get("section") if res.get("section") in SECTIONS else "기타"
    return {"light": light, "reason": str(res.get("reason", "")).strip()[:120], "headline": head, "lead": lead, "body": body,
            "section": sec, "tags": tags[:4], "slug": slugify(res.get("slug", "")) or slugify(head) or CFG.get("fallbackSlug", "news"),
            "conclusion": lead, "points": [], "articleAt": NOW.isoformat(timespec="seconds")}


def make_briefing(items, briefings, key):
    if any(b["date"] == TODAY for b in briefings):
        return "exists"
    if NOW.astimezone(KST).hour < LIM["briefingHourKST"] and not os.environ.get("FORCE_BRIEFING"):
        return "wait"
    day_items = [x for x in items if x.get("light") == "green" and x.get("headline") and x.get("addedAt", "") and dt.datetime.fromisoformat(x["addedAt"]).astimezone(KST).strftime("%Y-%m-%d") == TODAY]
    if len(day_items) < 2:  # 오늘 새로 쓴 초록 기사가 적으면 최근 24시간 초록 기사로 보충
        cut = (NOW - dt.timedelta(hours=24)).isoformat()
        day_items = [x for x in items if x.get("light") == "green" and x.get("headline") and x.get("addedAt", "") >= cut]
    day_items = sorted(day_items, key=lambda x: x.get("views", 0), reverse=True)[:12]
    if len(day_items) < 2:
        return "few"
    memo = "\n".join(f"{i + 1}. [{x.get('section', '')}] {x['headline']} — {x['lead']} ({CFG.get('tagLabel', '태그')}: {', '.join(x.get('tags', []))})" for i, x in enumerate(day_items))
    ptxt = "\n".join([
        f"너는 {CFG['outletKind']}의 편집자야. 오늘 '볼 만함(초록)'으로 판정한 {CFG.get('topicName', '자동차')} 기사들을 묶어 '오늘의 {CFG.get('topicName', '자동차')} 브리핑' 기사를 써.",
        "문체는 기사체(~했다, ~이다). 각 기사를 네 말로 요약하고, 입력에 없는 내용은 지어내지 마.",
        f"headline: 40자 안팎('오늘의 {CFG.get('topicName', '자동차')} 브리핑' 문구는 넣지 마). lead: 한 문장(100자 이내). body: 짧은 문단 3~5개({CFG.get('briefFlow', '주제')}별로 묶어서).",
        *CFG.get("promptExtra", []),
        "출처 표기·면책 문구는 쓰지 마(사이트가 따로 붙임).",
        "", "오늘의 초록 기사:", memo,
    ])
    res, gerr = gemini([{"text": ptxt}], key, schema=BRIEF_SCHEMA)
    if res is None:
        log("briefing fail", gerr)
        return "fail"
    body = [str(p).strip()[:500] for p in res.get("body", []) if str(p).strip()][:5]
    head, lead = str(res.get("headline", "")).strip()[:90], str(res.get("lead", "")).strip()[:200]
    if not head or not lead or len(body) < 2:
        return "bad"
    briefings.insert(0, {"date": TODAY, "headline": head, "lead": lead, "body": body, "ids": [x["id"] for x in day_items], "at": NOW.isoformat(timespec="seconds")})
    log("[briefing]", head)
    return "made"


# ---------- 메인 ----------
def main():
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        sys.exit("GEMINI_API_KEY missing")
    items = load(ITEMS_F, [])
    state = load(STATE_F, {"seen": {}, "daily": {}})
    seen = state.setdefault("seen", {})
    for it in items:
        seen.setdefault(it["id"], it.get("addedAt", NOW.isoformat()))
    day = state.setdefault("daily", {}).setdefault(TODAY, {"count": 0, "videoSec": 0, "videoCount": 0})

    # 1) 수집
    cands, errs = [], []
    with cf.ThreadPoolExecutor(8) as ex:
        for got, err in ex.map(rss, CFG["channels"]):
            cands += got
            if err:
                errs.append(err)
    ytkey = os.environ.get("YOUTUBE_API_KEY")
    if ytkey:
        cands += api_search(ytkey)
    log(f"rss entries {len(cands)}, rss errors {len(errs)}, api={'on' if ytkey else 'off'}")

    cutoff = NOW - dt.timedelta(hours=LIM["lookbackHours"])
    pool, uniq = [], set()
    for c in cands:
        if not c["id"] or c["id"] in seen or c["id"] in uniq:
            continue
        uniq.add(c["id"])
        try:
            pub = dt.datetime.fromisoformat(c["published"].replace("Z", "+00:00"))
        except Exception:
            continue
        if pub < cutoff:
            continue
        age_h = (NOW - pub).total_seconds() / 3600
        if c["shorts"]:
            seen[c["id"]] = NOW.isoformat()
            continue
        if c["views"] < LIM["minViews"]:
            if age_h > 36:
                seen[c["id"]] = NOW.isoformat()  # 오래됐는데 조회수 낮음 → 건너뜀
            continue  # 새 영상이면 다음 실행에서 다시 봄
        c["_score"] = c["views"] / (age_h + 2)
        pool.append(c)
    pool.sort(key=lambda c: c["_score"], reverse=True)

    cap = int(os.environ.get("MAX_ITEMS") or LIM["maxPerRun"])
    cap = max(0, min(cap, LIM["dailyCap"] - day["count"])) if not os.environ.get("MAX_ITEMS") else cap
    log(f"candidates {len(pool)}, this run cap {cap}, today so far {day['count']}")

    stats = {"done": 0, "transcript": 0, "video": 0, "meta": 0, "fail": 0, "skipped": 0, "tErrors": {}}
    video_run = 0
    new = []
    for c in pool:
        if stats["done"] >= cap:
            break
        info = watch_info(c["id"])
        dur = info.get("duration", 0)
        if info.get("live"):
            stats["skipped"] += 1
            continue
        if dur and dur < 61:
            seen[c["id"]] = NOW.isoformat()
            stats["skipped"] += 1
            continue
        desc = info.get("desc") or c["desc"]
        txt, terr = transcript(c["id"], c["lang"])
        mode = "transcript"
        base = prompt(c, "transcript")
        if txt:
            parts = [{"text": base + "\n\n자막:\n" + txt}]
        else:
            stats["tErrors"][terr] = stats["tErrors"].get(terr, 0) + 1
            can_video = (video_run < LIM["videoFallbackPerRun"] and day["videoCount"] < LIM["videoFallbackPerDay"] and dur <= LIM["videoMaxMinutes"] * 60)  # dur=0: watch 페이지가 막혀 길이를 모름 → 시도
            if can_video:
                mode = "video"
                clip = min(dur, LIM["videoClipSeconds"]) if dur else LIM["videoClipSeconds"]
                parts = [
                    {"file_data": {"file_uri": f"https://www.youtube.com/watch?v={c['id']}"}, "video_metadata": {"start_offset": "0s", "end_offset": f"{clip}s", "fps": 0.2}},
                    {"text": prompt(c, "video") + f"\n\n설명:\n{desc[:1500]}"},
                ]
            else:
                mode = "meta"
                parts = [{"text": prompt(c, "meta") + f"\n\n설명:\n{desc[:3000]}"}]
        res, gerr = gemini(parts, key)
        if res is None and mode == "video":
            log("video fallback failed:", gerr)
            mode = "meta"
            res, gerr = gemini([{"text": prompt(c, "meta") + f"\n\n설명:\n{desc[:3000]}"}], key)
        if res is None:
            stats["fail"] += 1
            log("gemini fail", c["id"], gerr)
            if gerr and gerr.startswith("HTTP 429"):
                break  # 할당량 소진: 다음 실행으로
            continue
        if mode == "video":
            video_run += 1
            day["videoCount"] += 1
            day["videoSec"] += min(dur or LIM["videoClipSeconds"], LIM["videoClipSeconds"])
        r = clean(res)
        if r is None:
            stats["fail"] += 1
            log("bad article json", c["id"])
            continue
        item = {
            "id": c["id"], "title": c["title"], "channel": c["channel"], "channelId": c["channelId"],
            "published": c["published"], "views": c["views"], "duration": dur,
            "thumb": f"https://i.ytimg.com/vi/{c['id']}/mqdefault.jpg",
            **r, "source": mode, "lowConfidence": mode == "meta",
            "partial": mode == "video" and (dur == 0 or dur > LIM["videoClipSeconds"]),
            "addedAt": NOW.isoformat(timespec="seconds"),
        }
        new.append(item)
        seen[c["id"]] = NOW.isoformat()
        stats["done"] += 1
        stats[mode] += 1
        day["count"] += 1
        log(f"[{r['light']}/{mode}] {c['title'][:60]}")
        time.sleep(4.5)

    # 1-b) 남은 영상 분석 한도로 '신뢰도 낮음' 요약을 영상 기반으로 다시 요약 (최신순)
    upgraded = 0
    for it in sorted(items, key=lambda x: x.get("published", ""), reverse=True):
        if video_run >= LIM["videoFallbackPerRun"] or day["videoCount"] >= LIM["videoFallbackPerDay"]:
            break
        if not it.get("lowConfidence") or it.get("upgradeTried") or it.get("duration", 0) > LIM["videoMaxMinutes"] * 60:
            continue
        it["upgradeTried"] = True
        clip = min(it.get("duration") or LIM["videoClipSeconds"], LIM["videoClipSeconds"])
        res, gerr = gemini([
            {"file_data": {"file_uri": f"https://www.youtube.com/watch?v={it['id']}"}, "video_metadata": {"start_offset": "0s", "end_offset": f"{clip}s", "fps": 0.2}},
            {"text": prompt(it, "video")},
        ], key)
        video_run += 1
        day["videoCount"] += 1
        if res is None:
            log("upgrade fail", it["id"], gerr)
            if gerr and gerr.startswith("HTTP 429"):
                break
            continue
        r = clean(res)
        if r is None:
            continue
        day["videoSec"] += clip
        it.update(r)
        it.update({"source": "video", "lowConfidence": False, "partial": (it.get("duration", 0) == 0 or it.get("duration", 0) > LIM["videoClipSeconds"])})
        upgraded += 1
        log(f"[upgrade {it['light']}] {it['title'][:60]}")
        time.sleep(4.5)
    stats["upgraded"] = upgraded

    # 1-c) 기존 요약(기사 형식 이전)을 기사로 다시 쓰기: 텍스트 호출만 쓰고 영상 한도는 쓰지 않는다
    rewritten = 0
    for it in sorted(items, key=lambda x: x.get("published", ""), reverse=True):
        if rewritten >= LIM["rewritePerRun"]:
            break
        budget_left = video_run < LIM["videoFallbackPerRun"] and day["videoCount"] < LIM["videoFallbackPerDay"]
        if it.get("headline") or (it.get("lowConfidence") and not it.get("upgradeTried") and budget_left):
            continue  # 신뢰도 낮음 항목은 영상 한도가 남을 때 영상 기반으로 재작성, 한도가 없으면 저장된 메모로 재작성
        memo = f"판정 {it.get('light')} · {it.get('reason', '')}\n결론: {it.get('conclusion', '')}\n요점:\n" + "\n".join("- " + p for p in it.get("points", []))
        res, gerr = gemini([{"text": prompt(it, "summary") + "\n\n" + memo}], key)
        if res is None:
            log("rewrite fail", it["id"], gerr)
            if gerr and gerr.startswith("HTTP 429"):
                break
            continue
        r = clean(res)
        if r is None:
            it["rewriteTried"] = it.get("rewriteTried", 0) + 1
            continue
        r["light"] = it.get("light", r["light"])  # 신호등 판정은 유지
        r["points"] = it.get("points", [])
        r["tags"] = r["tags"] or it.get("tags", [])
        it.update(r)
        rewritten += 1
        log(f"[rewrite {it['light']}] {r['headline'][:50]}")
        time.sleep(4.5)
    stats["rewritten"] = rewritten

    # 1-d) 오늘의 자동차 브리핑: 하루 1회, 그날의 초록 기사로 Gemini 1회 호출
    briefings = load(DATA / "briefings.json", [])
    stats["briefing"] = make_briefing(items + new, briefings, key)
    save(DATA / "briefings.json", briefings[:LIM["briefingKeep"]])

    # 2) 저장 + 보관
    items = new + items
    items.sort(key=lambda x: x.get("published", ""), reverse=True)
    keep_after = (NOW - dt.timedelta(days=LIM["retentionDays"])).isoformat()
    keep, old = [], []
    for it in items:
        (keep if it.get("published", "") >= keep_after and len(keep) < LIM["maxItems"] else old).append(it)
    for it in old:
        ym = it.get("published", "")[:7] or "unknown"
        af = DATA / "archive" / f"{ym}.json"
        arr = load(af, [])
        if not any(a["id"] == it["id"] for a in arr):
            arr.append({k: it[k] for k in ("id", "title", "channel", "published", "light", "reason", "tags", "headline", "section", "slug") if k in it})
            save(af, arr)
    save(ITEMS_F, keep)
    prune = (NOW - dt.timedelta(days=45)).isoformat()
    state["seen"] = {k: v for k, v in seen.items() if v >= prune}
    state["daily"] = {k: v for k, v in state["daily"].items() if k >= (NOW - dt.timedelta(days=14)).astimezone(KST).strftime("%Y-%m-%d")}
    tot = stats["transcript"] + stats["video"] + stats["meta"]
    state["lastRun"] = {"at": NOW.isoformat(timespec="seconds"), **{k: v for k, v in stats.items()}, "transcriptRate": round(stats["transcript"] / tot, 2) if tot else None, "rssErrors": len(errs), "api": bool(ytkey)}
    save(STATE_F, state)
    log("run stats", json.dumps(state["lastRun"], ensure_ascii=False))

    # 3) 사이트 생성
    import build_site
    build_site.build(keep, state, briefings)


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).parent))
    main()
