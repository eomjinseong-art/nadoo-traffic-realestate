"""data/items.json (+ briefings.json) → site/ 정적 파일 (뉴스 매체형).

index.html, section/*.html, news/<slug>-<id>.html, briefing*.html, about.html, v/<id>.html(옛 주소 이동), data/*.json, sitemap.xml, robots.txt
"""
import datetime as dt
import html
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
CFG = json.loads((ROOT / "config/topic.json").read_text(encoding="utf-8"))
LIGHTS = ["green", "yellow", "red"]
LABEL = {"green": "볼 만함", "yellow": "요약으로 충분", "red": "건너뛰어도 됨"}
COLNAME = {"green": "초록 · 볼 만함", "yellow": "노랑 · 요약으로 충분", "red": "빨강 · 건너뛰어도 됨"}
KST = dt.timezone(dt.timedelta(hours=9))
WEEK = "월화수목금토일"
SEC = {s["label"]: s["key"] for s in CFG["sections"]}
SECKEY2LABEL = {v: k for k, v in SEC.items()}
BASE = CFG["siteUrl"]
NAME = CFG["siteName"]
DISC = {
    "coupang": "이 게시물은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.",
    "cpa": "이 광고는 제휴(CPA) 마케팅이 포함되어 있으며, 상담·가입이 이뤄지면 운영자가 수수료를 받을 수 있습니다.",
}
E = lambda s: html.escape(str(s), quote=True)
COUPANG_URL = "https://link.coupang.com/a/hsdzLh1vB6"
HOME_DISC = "이 게시물은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다."


TOPIC = CFG.get("topicName", "자동차")
BRIEF = f"오늘의 {TOPIC} 브리핑"
_ALLADS = (CFG.get("homeColumnAds") or []) + [a for k, v in CFG["monetization"].items() if isinstance(v, list) for a in v]
AD_KINDS = "쿠팡 파트너스와 제휴(CPA)" if any(a.get("type") == "cpa" for a in _ALLADS) else "쿠팡 파트너스"


def net_nav():
    net = CFG.get("network") or []
    if not net:
        return ""
    return ('<nav class="net" aria-label="나두 신호등 사이트">' + "".join(
        f'<a href="{E(n["url"])}"' + (' class="on" aria-current="page"' if n["id"] == CFG["id"] else "") + f'>{E(n["label"])}</a>' for n in net) + "</nav>")


def notice():
    return f'<p class="notice">{CFG["homeNotice"]}</p>' if CFG.get("homeNotice") else ""


def fill(tpl, extra=None):
    rep = {
        "SITE_NAME": CFG["siteName"], "SITE_SHORT": CFG["siteShort"], "SITE_URL": CFG["siteUrl"],
        "TAGLINE": CFG["tagline"], "DESCRIPTION": CFG["description"], "KEYWORDS": ", ".join(CFG["seoKeywords"]),
        "COUNTER_NS": CFG["counterNamespace"], "COUPANG_URL": COUPANG_URL, "DISCLOSURE": HOME_DISC,
        "TAG_LABEL": CFG.get("tagLabel", "태그"),
        "GSC_TOKEN": CFG.get("googleSiteVerification", ""),
        "RAW_NET": net_nav(), "RAW_NOTICE": notice(),
    }
    rep.update(extra or {})
    for k, v in rep.items():
        tpl = tpl.replace("{{" + k + "}}", v if k.startswith("RAW_") else html.escape(str(v), quote=True))
    return tpl


def home_ad(ad):
    return (f'<aside class="ad" aria-label="광고"><a href="{COUPANG_URL}" target="_blank" rel="sponsored noopener noreferrer nofollow">'
            f'<span class="ad-emoji" aria-hidden="true">{html.escape(ad["emoji"])}</span><span class="ad-body"><span class="ad-top"><span class="ad-label">광고</span>'
            f'<b>{html.escape(ad["title"])}</b></span><span class="ad-copy">{html.escape(ad["copy"])}</span><span class="ad-cta">{html.escape(ad["cta"])} →</span></span></a>'
            f'<p class="ad-disc">{HOME_DISC}</p></aside>')



# ---------- 공통 ----------
def dump(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def put(rel, text):
    p = SITE / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists() or p.read_text(encoding="utf-8") != text:
        p.write_text(text, encoding="utf-8")


def kst(iso):
    return dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(KST)


def short(iso):
    return kst(iso).strftime("%m.%d %H:%M") if iso else ""


def longt(iso):
    return kst(iso).strftime("%Y.%m.%d %H:%M") + " KST" if iso else ""


def date_text(d=None):
    d = d or dt.datetime.now(KST)
    return f"{d.year}년 {d.month}월 {d.day}일 {WEEK[d.weekday()]}요일"


def guess_section(it):
    t = f"{it.get('title', '')} {' '.join(it.get('tags', []))}".lower()
    for pat, label in CFG.get("guessRules", []):
        if re.search(pat, t):
            return label
    return CFG["sections"][-1]["label"]


def norm(it):
    """기사 형식 전의 옛 요약도 같은 모양으로."""
    sec = it.get("section") if it.get("section") in SEC else guess_section(it)
    slug = it.get("slug") or "-".join(re.findall(r"[a-z0-9]+", it.get("title", "").lower())[:6]) or CFG.get("fallbackSlug", "news")
    slug = re.sub(r"[^a-z0-9-]+", "", slug)[:60].strip("-")
    if not re.search(r"[a-z]{3}", slug):
        slug = CFG.get("fallbackSlug", "news")
    o = dict(it)
    o.update({
        "headline": it.get("headline") or it.get("title", ""),
        "lead": it.get("lead") or it.get("conclusion", "") or it.get("reason", ""),
        "body": it.get("body") or [],
        "section": sec, "skey": SEC[sec],
        "url": f"/news/{slug}-{it['id']}",
        "addedAt": it.get("addedAt") or it.get("published", ""),
    })
    return o


# ---------- 광고 ----------
def pick(seq, key):
    return seq[sum(map(ord, key)) % len(seq)] if seq else None


def ad_card(ad, model=""):
    title = ad["title"].replace("{model}", model) if model else ad["title"].replace("{model} ", "").replace("{model}", CFG.get("adModelFallback", ""))
    days = f' data-days="{",".join(map(str, ad["days"]))}"' if ad.get("days") else ""
    return (f'<aside class="ad" aria-label="광고"{days}><a href="{E(ad["url"])}" target="_blank" rel="sponsored noopener noreferrer nofollow">'
            f'<span class="ad-emoji" aria-hidden="true">{E(ad["emoji"])}</span><span class="ad-body"><span class="ad-top"><span class="ad-label">광고</span>'
            f'<b>{E(title)}</b></span><span class="ad-copy">{E(ad["copy"])}</span><span class="ad-cta">{E(ad["cta"])} →</span></span></a>'
            f'<p class="ad-disc">{E(DISC[ad["type"]])}</p></aside>')


def group_ads(name, key, model):
    m = CFG["monetization"]
    cand = [a for a in m.get(name, []) if a.get("url")]
    mon = dt.datetime.now(KST).month  # 계절 한정 상품은 철이 아니면 제외
    cand = [a for a in cand if not a.get("months") or mon in a["months"]] or cand[:1]
    if not cand:
        return ""
    if any(a.get("days") for a in cand):  # 요일별 모집 제한이 있어 후보를 모두 싣고 app.js가 오늘 가능한 것 하나만 보임
        return '<div class="ad-slot" data-pick="' + E(key) + '">' + "".join(ad_card(a, model) for a in cand) + "</div>"
    return ad_card(pick(cand, key), model)


def ad_pair(section, key, model=""):
    plan = CFG["monetization"]["plan"].get(section) or CFG["monetization"]["plan"]["home"]
    out = []
    for g in plan:
        h = group_ads(g, key + g, model)
        if h:
            out.append(h)
        if len(out) == 2:
            break
    return out + [""] * (2 - len(out))


# ---------- 레이아웃 ----------
def chrome_top(active=""):
    return ('<header class="top"><div class="signal" role="img" aria-label="신호등: 초록 볼 만함, 노랑 요약으로 충분, 빨강 건너뛰어도 됨">'
            '<a class="lamp green" href="/" aria-label="볼 만함"><i></i></a>'
            '<a class="lamp yellow" href="/" aria-label="요약으로 충분"><i></i></a>'
            '<a class="lamp red" href="/" aria-label="건너뛰어도 됨"><i></i></a></div></header>')


def cross_links(key):
    cl = CFG["crossLinks"]
    chosen, i = [cl[0]], sum(map(ord, key))  # 오토픽스는 항상, 나머지 영화·차량 아카이브는 기사마다 돌려서
    rest = cl[1:]
    chosen += [rest[(i + k * 3) % len(rest)] for k in range(2)]
    seen, out = set(), []
    for c in chosen:
        if c["url"] not in seen:
            seen.add(c["url"])
            out.append(c)
    return ('<section class="cross"><h2>함께 보면 좋은 곳</h2><ul>' + "".join(f'<li><a href="{E(c["url"])}" target="_blank" rel="noopener">{E(c["title"])}</a><span>{E(c["desc"])}</span></li>' for c in out) + "</ul></section>")


def footer(extra=""):
    return ('<footer class="foot"><div class="wrap">' + extra +
            f'<p class="disc"><b>{E(NAME)}</b>은 AI(Gemini)가 유튜브 영상을 읽고 기사 형식으로 정리하는 <b>{E(CFG["outletKind"])}</b>입니다. 언론사가 아니며 특정 언론사와 관련이 없습니다. '
            '기사는 AI가 작성하므로 틀릴 수 있고, 판단 전에 원본 영상을 확인해 주세요. 영상과 그 권리는 각 채널에 있습니다.</p>'
            f'<p class="disc">이 사이트에는 {AD_KINDS} 광고가 포함되어 있으며, 링크를 통해 구매·상담이 이뤄지면 운영자가 수수료를 받을 수 있습니다. 광고에는 「광고」 표시를 했습니다.</p>'
            '<p class="links"><a href="/about">운영 원칙</a> · <span>나두 — 나의 모든 일상을 AI와 함께</span></p>'
            '</div></footer>')


def page(title, desc, path, body, active="", og="website", extra_head="", jsonld=None, image="", robots=""):
    url = f"{BASE}{path}"
    ld = f'<script type="application/ld+json">{json.dumps(jsonld, ensure_ascii=False, separators=(",", ":"))}</script>' if jsonld else ""
    img = f'<meta property="og:image" content="{E(image)}">' if image else ""
    return f'''<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{E(title)}</title>
<meta name="description" content="{E(desc)}">
<meta name="keywords" content="{E(", ".join(CFG["seoKeywords"]))}">
{("<meta name=\"google-site-verification\" content=\"" + E(CFG["googleSiteVerification"]) + "\">") if CFG.get("googleSiteVerification") else ""}
{f'<meta name="robots" content="{robots}">' if robots else ""}
<link rel="canonical" href="{E(url)}">
<meta property="og:type" content="{og}">
<meta property="og:locale" content="ko_KR">
<meta property="og:site_name" content="{E(NAME)}">
<meta property="og:title" content="{E(title)}">
<meta property="og:description" content="{E(desc)}">
<meta property="og:url" content="{E(url)}">
{img}
<meta name="twitter:card" content="{'summary_large_image' if image else 'summary'}">
<meta name="theme-color" content="#f3eee6">
<link rel="icon" href="/favicon.svg">
<link rel="stylesheet" href="/style.css">
{extra_head}{ld}
</head>
<body>
{net_nav()}
{chrome_top(active)}
{notice()}
{body}
<script>window.__NS = "{E(CFG["counterNamespace"])}"; window.__HOST = "{E(BASE)}";</script>
<script src="/app.js" defer></script>
</body>
</html>
'''


def hl(it, show_lead=False):
    lead = f'<p class="lead-s">{E(it["lead"])}</p>' if show_lead else ""
    return (f'<li class="hl {it["light"]}"><i class="dot {it["light"]}" title="{LABEL[it["light"]]}"></i><div><a href="{it["url"]}">{E(it["headline"])}</a>{lead}'
            f'<span class="meta">{E(it["section"])} · {short(it["addedAt"])}</span></div></li>')


# ---------- 홈 ----------
def top5(arr):
    g = [x for x in arr if x["light"] == "green"]
    cut = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=36)).isoformat()
    recent = [x for x in g if x["addedAt"] >= cut]
    pool = sorted(recent if len(recent) >= 5 else g, key=lambda x: (bool(x.get("body")), x.get("views", 0), x["addedAt"]), reverse=True)  # 기사 형식으로 쓴 글을 먼저
    return pool[:5]


def home(arr, briefings, size):
    t = top5(arr)
    top = ""
    if t:
        lead, rest = t[0], t[1:]
        top = (f'<section class="top5"><h2><i class="dot green"></i>오늘의 초록 TOP 5</h2><div class="top5-in">'
               f'<article class="big"><span class="sec">{E(lead["section"])}</span><h3><a href="{lead["url"]}">{E(lead["headline"])}</a></h3><p>{E(lead["lead"])}</p><span class="meta">{short(lead["addedAt"])}</span></article>'
               f'<ol class="rest" start="2">' + "".join(f'<li><a href="{x["url"]}">{E(x["headline"])}</a><span class="meta">{E(x["section"])} · {short(x["addedAt"])}</span></li>' for x in rest) + "</ol></div></section>")
    brief = ""
    if briefings:
        b = briefings[0]
        brief = f'<p class="brief-strip"><b>{BRIEF}</b> <a href="/briefing/{b["date"]}">{E(b["headline"])} →</a></p>'
    cols = ""
    for L in LIGHTS:
        xs = [x for x in arr if x["light"] == L]
        lis = "".join(hl(x) for x in xs[:size]) or '<li class="empty">아직 이 색으로 판정된 영상이 없어요.</li>'
        cols += (f'<section class="col" id="col-{L}" data-light="{L}"><h2><i class="dot {L}"></i>{COLNAME[L]} <em id="t-{L}">{len(xs)}</em></h2>'
                 f'<ul class="list">{lis}</ul><button class="more" type="button"{"" if len(xs) > size else " hidden"}>더 보기</button></section>')
    a1, a2 = ad_pair("home", "home")
    body = (f'<main class="wrap home">{top}{brief}'
            '<nav class="tabs" aria-label="신호등 색 선택"><button data-tab="green" class="t-green">초록</button><button data-tab="yellow" class="t-yellow">노랑</button><button data-tab="red" class="t-red">빨강</button></nav>'
            f'<div class="board" id="board">{cols}</div>{a1}{cross_links("home")}</main>' + footer(a2))
    ld = {"@context": "https://schema.org", "@type": "WebSite", "name": NAME, "url": BASE + "/", "inLanguage": "ko", "description": CFG["description"]}
    return page(f"{NAME} — {CFG['tagline']}", CFG["description"], "/", body, "home", jsonld=ld)


# ---------- 기사 ----------
def article(it, arr, tpl_related):
    pid, vid = it["id"], it["id"]
    model = (it.get("tags") or [""])[0]
    a1, a2 = ad_pair(it["section"], pid, model)
    paras = it["body"]
    if paras:
        blocks = [f"<p>{E(p)}</p>" for p in paras]
    else:  # 기사 형식으로 다시 쓰기 전의 요약: 요점 목록으로 대신
        blocks = ["<ul class=\"points\">" + "".join(f"<li>{E(p)}</li>" for p in it.get("points", [])) + "</ul>"] if it.get("points") else []
    cut = min(2, len(blocks))
    mid = "".join(blocks[:cut]) + a1 + "".join(blocks[cut:])
    pub, mod = it["addedAt"], it.get("articleAt") or it["addedAt"]
    related = [x for x in arr if x["id"] != pid and x["section"] == it["section"]][:5] or [x for x in arr if x["id"] != pid][:5]
    rel = '<section class="related"><h2>같은 섹션의 다른 기사</h2><ul class="list">' + "".join(hl(x) for x in related) + "</ul></section>" if related else ""
    models = f'<p class="models"><b>관련 {E(CFG.get('tagLabel', '태그'))}</b> {" · ".join(E(t) for t in it.get("tags", []))}</p>' if it.get("tags") else ""
    watch = f"https://www.youtube.com/watch?v={vid}"
    body = f'''<main class="wrap art-wrap"><article class="art {it["light"]}">
<p class="crumb"><a href="/">홈</a> › <a href="/section/{it["skey"]}">{E(it["section"])}</a></p>
<p class="verdict"><i class="dot {it["light"]}"></i><b>{LABEL[it["light"]]}</b><span>{E(it.get("reason", ""))}</span></p>
<h1>{E(it["headline"])}</h1>
<p class="lead">{E(it["lead"])}</p>
<p class="byline"><time datetime="{kst(pub).isoformat(timespec="seconds")}">{longt(pub)}</time> · {E(it["section"])} · AI 영상 요약 기사</p>
<div class="txt">{mid}</div>
<div class="pl-frame"><iframe src="https://www.youtube-nocookie.com/embed/{vid}" title="{E(it["title"])}" loading="lazy" allow="encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe></div>
<p class="source">출처: {E(it["channel"])} 영상 — <a href="{watch}" target="_blank" rel="noopener nofollow">원본 보기 ↗</a></p>
{models}
{a2}
</article>{rel}{cross_links(pid)}</main>''' + footer()
    desc = f"{it['lead']}"[:160]
    ld = {"@context": "https://schema.org", "@type": "NewsArticle", "headline": it["headline"][:110], "description": it["lead"],
          "datePublished": kst(pub).isoformat(timespec="seconds"), "dateModified": kst(mod).isoformat(timespec="seconds"), "inLanguage": "ko",
          "articleSection": it["section"], "keywords": ", ".join(it.get("tags", [])), "image": [f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"],
          "mainEntityOfPage": f"{BASE}{it['url']}", "isBasedOn": watch,
          "author": {"@type": "Organization", "name": NAME, "url": BASE + "/"},
          "publisher": {"@type": "Organization", "name": NAME, "url": BASE + "/"}}
    ex = f'<meta property="article:published_time" content="{kst(pub).isoformat(timespec="seconds")}"><meta property="article:modified_time" content="{kst(mod).isoformat(timespec="seconds")}"><meta property="article:section" content="{E(it["section"])}">'
    return page(f"{it['headline']} | {NAME}", desc, it["url"], body, it["skey"], og="article", extra_head=ex, jsonld=ld, image=f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg")


# ---------- 섹션 / 브리핑 / 소개 ----------
def section_page(s, arr):
    xs = [x for x in arr if x["skey"] == s["key"]][:120]
    lis = "".join(hl(x, True) for x in xs) or '<li class="empty">아직 이 섹션 기사가 없어요.</li>'
    a1, a2 = ad_pair(s["label"], "sec" + s["key"])
    body = f'<main class="wrap list-wrap"><h1 class="sec-h">{E(s["label"])}</h1><ul class="list">{lis}</ul>{a1}{cross_links("sec" + s["key"])}</main>' + footer(a2)
    return page(f"{s['label']} {TOPIC} 영상 요약 | {NAME}", f"{s['label']} 관련 {TOPIC} 유튜브 영상을 AI가 기사 형식으로 요약했어요.", f"/section/{s['key']}", body, s["key"])


def briefing_page(b, byid):
    picks = [byid[i] for i in b["ids"] if i in byid]
    plist = '<section class="related"><h2>오늘의 초록 기사</h2><ul class="list">' + "".join(hl(x, True) for x in picks) + "</ul></section>" if picks else ""
    a1, a2 = ad_pair("home", "brief" + b["date"])
    paras = [f"<p>{E(p)}</p>" for p in b["body"]]
    cut = min(2, len(paras))
    d = dt.date.fromisoformat(b["date"])
    body = f'''<main class="wrap art-wrap"><article class="art green"><p class="crumb"><a href="/">홈</a> › <a href="/briefing">오늘의 브리핑</a></p>
<p class="verdict"><i class="dot green"></i><b>{BRIEF}</b><span>{d.year}년 {d.month}월 {d.day}일 {WEEK[d.weekday()]}요일</span></p>
<h1>{E(b["headline"])}</h1><p class="lead">{E(b["lead"])}</p>
<p class="byline"><time datetime="{kst(b["at"]).isoformat(timespec="seconds")}">{longt(b["at"])}</time> · AI 영상 요약 기사</p>
<div class="txt">{"".join(paras[:cut])}{a1}{"".join(paras[cut:])}</div>{a2}</article>{plist}{cross_links("brief" + b["date"])}</main>''' + footer()
    ld = {"@context": "https://schema.org", "@type": "NewsArticle", "headline": b["headline"][:110], "description": b["lead"], "datePublished": kst(b["at"]).isoformat(timespec="seconds"),
          "inLanguage": "ko", "articleSection": "브리핑", "mainEntityOfPage": f"{BASE}/briefing/{b['date']}", "author": {"@type": "Organization", "name": NAME}, "publisher": {"@type": "Organization", "name": NAME}}
    return page(f"{b['headline']} | {NAME}", b["lead"][:160], f"/briefing/{b['date']}", body, "brief", og="article", jsonld=ld)


def briefing_index(briefings):
    lis = "".join(f'<li class="hl green"><i class="dot green"></i><div><a href="/briefing/{b["date"]}">{E(b["headline"])}</a><p class="lead-s">{E(b["lead"])}</p><span class="meta">{b["date"]}</span></div></li>' for b in briefings) or '<li class="empty">첫 브리핑은 오늘 저녁 21시 이후에 올라와요.</li>'
    body = f'<main class="wrap list-wrap"><h1 class="sec-h">{BRIEF}</h1><p class="desc">하루 한 번, 그날 초록(볼 만함)으로 판정한 영상 기사를 묶어 정리해요.</p><ul class="list">{lis}</ul></main>' + footer()
    return page(f"{BRIEF} | {NAME}", f"하루 한 번, 그날 볼 만한 {TOPIC} 유튜브 영상을 AI가 묶어 정리합니다.", "/briefing", body, "brief")


def about_page():
    L = CFG["limits"]
    body = f'''<main class="wrap art-wrap"><article class="art about"><h1>운영 원칙</h1>
<p class="lead">{E(NAME)}은 {E(CFG["outletKind"])}입니다. 사람이 쓴 기사가 아니라, AI가 공개된 유튜브 영상을 읽고 기사 형식으로 정리한 글을 모아 보여 드립니다.</p>
<h2>우리는 무엇인가요</h2>
<p>{E(TOPIC)} 유튜브 영상이 볼 만한지 먼저 알려 드리는 서비스입니다. 언론사가 아니며, 특정 언론사·방송사와 관련이 없습니다. 기사처럼 보이도록 제목·리드·본문 형식을 쓰지만 취재나 검증을 거친 보도가 아니라 영상 내용의 요약입니다.</p>
<h2>어떻게 만드나요</h2>
<ul><li>{E(TOPIC)} 채널의 새 영상을 {L["lookbackHours"]}시간 이내 것만 모아, 쇼츠·라이브·조회수가 너무 낮은 영상은 제외합니다.</li>
<li>영상 자막을 읽어 요약하고, 자막을 못 받으면 영상 앞부분이나 제목·설명으로 요약합니다. AI(Gemini)가 작성합니다.</li>
<li>영상 속 문장을 길게 옮기지 않고 AI가 자기 말로 풀어 쓰며, 모든 글에 <b>출처: 채널 이름과 원본 영상 링크</b>를 답니다. 기사 안에서 영상을 바로 볼 수 있습니다.</li>
<li>하루 한 번 그날의 초록 기사를 묶어 ‘{E(BRIEF)}’을 씁니다.</li></ul>
<h2>신호등 판정 기준</h2>
<ul><li><b>초록 · 볼 만함</b> 영상을 직접 볼 가치가 있습니다. {E(CFG.get('aboutGreen', '알찬 정보가 있어요.'))}</li>
<li><b>노랑 · 요약으로 충분</b> 정보는 있지만 기사 정도로 충분하거나 잡담이 섞여 있어요.</li>
<li><b>빨강 · 건너뛰어도 됨</b> {E(CFG.get('aboutRed', '낚시 제목, 광고·협찬 위주, 알맹이가 없는 영상이에요.'))}</li></ul>{('<p><b>' + E(CFG['aboutExtra']) + '</b></p>') if CFG.get('aboutExtra') else ''}
<p>판정은 AI의 참고용 의견입니다. 틀릴 수 있으니 중요한 결정 전에는 원본 영상과 공식 자료를 확인해 주세요.</p>
<h2>광고와 제휴</h2>
<p>이 사이트에는 {AD_KINDS} 광고가 있습니다. 링크를 통해 구매하거나 상담이 이뤄지면 운영자가 수수료를 받을 수 있고, 이용자가 내는 금액은 달라지지 않습니다. 광고에는 「광고」 표시와 고지 문구를 붙이며, 광고 여부가 신호등 판정이나 기사 내용에 영향을 주지 않습니다.</p>
<h2>저작권·정정·삭제</h2>
<p>영상·썸네일의 권리는 각 채널에 있습니다. 채널 운영자가 요약 게재 중단을 원하거나 잘못된 내용을 발견하면 <a href="{E(CFG["contactUrl"])}" target="_blank" rel="noopener">나두 링크 허브</a>를 통해 알려 주세요. 확인 후 정정하거나 내리겠습니다.</p>
<p>나두 — 나의 모든 일상을 AI와 함께.</p></article></main>''' + footer()
    return page(f"운영 원칙 | {NAME}", f"{NAME}은 AI가 유튜브 영상을 요약해 기사 형식으로 보여 주는 {CFG['outletKind']}입니다. 작성 방식, 판정 기준, 광고 고지를 안내합니다.", "/about", body, "about")


# ---------- 빌드 ----------
def build(items, state, briefings=None):
    briefings = [dict(b, headline=re.sub(r"^" + re.escape(BRIEF) + r"[:\s\-]*", "", b["headline"]) or b["headline"]) for b in (briefings or [])]
    tpl_dir = ROOT / "templates"
    SITE.mkdir(exist_ok=True)
    for name in ("app.js", "style.css", "favicon.svg"):
        shutil.copy(tpl_dir / name, SITE / name)
    arr = sorted((norm(x) for x in items), key=lambda x: x["addedAt"], reverse=True)
    size = CFG["limits"]["chunkSize"]

    put("index.html", fill((tpl_dir / "index.html").read_text(encoding="utf-8"), {
        "RAW_HOME_ADS": json.dumps(CFG.get("homeColumnAds") or [], ensure_ascii=False, separators=(",", ":")),
    }))
    put("about.html", about_page())
    put("briefing.html", briefing_index(briefings))
    for s in CFG["sections"]:
        put(f"section/{s['key']}.html", section_page(s, arr))
    byid = {x["id"]: x for x in arr}
    for b in briefings:
        put(f"briefing/{b['date']}.html", briefing_page(b, byid))

    # 기사 페이지 + 옛 /v/ 주소 이동
    want_n, want_v = set(), set()
    for it in arr:
        fn = it["url"].split("/news/")[1] + ".html"
        want_n.add(fn)
        put(f"news/{fn}", article(it, arr, None))
        want_v.add(f"{it['id']}.html")
        put(f"v/{it['id']}.html", f'<!doctype html><meta charset="utf-8"><title>{E(it["headline"])}</title><link rel="canonical" href="{BASE}{it["url"]}"><meta http-equiv="refresh" content="0;url={it["url"]}"><meta name="robots" content="noindex"><a href="{it["url"]}">기사 보기</a>')
    for d, want in (("news", want_n), ("v", want_v), ("briefing", {f"{b['date']}.html" for b in briefings})):
        dd = SITE / d
        if dd.exists():
            for f in dd.glob("*.html"):
                if f.name not in want:
                    f.unlink()

    # 더 보기용 데이터 조각(가벼운 필드만)
    data = SITE / "data"
    if data.exists():
        shutil.rmtree(data)
    keep_keys = ("id", "title", "headline", "lead", "channel", "published", "addedAt", "duration", "light", "reason", "points", "slug", "url", "section")
    chunks, counts = {}, {}
    for L in LIGHTS:
        xs = [{k: x.get(k) for k in keep_keys} for x in arr if x["light"] == L]
        counts[L] = len(xs)
        n = max(1, (len(xs) + size - 1) // size)
        chunks[L] = n
        for i in range(n):
            dump(data / f"{L}-{i}.json", xs[i * size:(i + 1) * size])
    lr = state.get("lastRun", {})
    dump(data / "meta.json", {"updatedAt": lr.get("at"), "counts": counts, "chunks": chunks, "total": len(arr), "chunkSize": size})

    # sitemap / robots
    today = dt.datetime.now(KST).date().isoformat()
    urls = [f"<url><loc>{BASE}/</loc><lastmod>{today}</lastmod><changefreq>hourly</changefreq></url>",
            f"<url><loc>{BASE}/about</loc><lastmod>{today}</lastmod></url>", f"<url><loc>{BASE}/briefing</loc><lastmod>{today}</lastmod></url>"]
    urls += [f"<url><loc>{BASE}/section/{s['key']}</loc><lastmod>{today}</lastmod><changefreq>hourly</changefreq></url>" for s in CFG["sections"]]
    urls += [f"<url><loc>{BASE}/briefing/{b['date']}</loc><lastmod>{b['date']}</lastmod></url>" for b in briefings]
    urls += [f"<url><loc>{BASE}{it['url']}</loc><lastmod>{kst(it.get('articleAt') or it['addedAt']).date().isoformat()}</lastmod></url>" for it in arr]
    put("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(urls) + "</urlset>\n")
    put("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {BASE}/sitemap.xml\n")


if __name__ == "__main__":
    ld = lambda n, d: json.loads((ROOT / n).read_text(encoding="utf-8")) if (ROOT / n).exists() else d
    build(ld("data/items.json", []), ld("data/state.json", {}), ld("data/briefings.json", []))
