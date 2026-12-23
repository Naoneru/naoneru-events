import json
import os
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from urllib.parse import urljoin, quote
import requests
from bs4 import BeautifulSoup

USERNAME = "Naoneru"
MIN_YEAR = 2016
BASE_URL = f"https://www.eventernote.com/users/{USERNAME}/events"
EVENTS_CACHE_FILE = "events_cache.json"
ACTORS_CACHE_FILE = "actors_cache.json"
AVATAR_DIR = "avatars"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "ja,en-US;q=0.9,en;q=0.8"
}

WIKI_HEADERS = {
    "User-Agent": "NaoneruEventArchive/1.0 (https://github.com/Naoneru/naoneru-events)"
}

# 如有极少数冷门新人或刚移籍维基未更新，可在此手动覆盖
MANUAL_OVERRIDES = {
    "鈴木みのり": {"agency": "青二プロダクション", "official_url": "https://www.aoni.co.jp/search/suzuki-minori.html"}
}

PREF_KEYWORDS = {
    "東京": ["東京", "新宿", "渋谷", "SHIBUYA", "池袋", "秋葉原", "有明", "お台場", "科学技術館", "サイエンスホール", "武道館", "中野", "恵比寿", "浜離宮", "有楽町", "大手町", "神田", "赤坂", "六本木", "品川", "銀座", "豊洲", "日比谷", "代官山", "高田馬場", "三鷹", "下北沢", "浅草", "雷5656", "星陵", "全電通", "二子玉川", "光が丘", "羽田", "明治大学", "中央大学", "学習院", "専修大学", "高千穂大学", "多摩", "聖蹟桜ヶ丘", "錦糸町", "上野", "一ツ橋", "文化放送", "メディアプラス", "虎ノ門", "ニッショー", "麹町", "松涛", "歌舞伎町", "汐留", "書泉", "北とぴあ", "山野ホール", "証券会館", "丸ビル"],
    "神奈川": ["神奈川", "横浜", "川崎", "パシフィコ", "Kアリーナ", "カルッツ", "チネチッタ", "クラブチッタ", "赤レンガ", "ブルク13", "新都市ホール", "はまぎん", "チッタデッラ"],
    "埼玉": ["埼玉", "さいたま", "所沢", "ベルーナ", "西武ドーム", "大宮", "川越", "三郷", "サクラタウン", "レイボック", "ステラタウン", "けやきひろば"],
    "千葉": ["千葉", "幕張", "船橋", "中山競馬場"],
    "群馬": ["群馬", "前橋", "高崎", "グリーンドーム"],
    "栃木": ["栃木", "宇都宮", "オリオンスクエア"],
    "茨城": ["茨城", "大洗"],
    "静岡": ["静岡", "七間町", "清水テルサ", "グランシップ"],
    "愛知": ["愛知", "名古屋", "栄", "ダイアモンドホール", "ナディアパーク", "ブロッサ"],
    "大阪": ["大阪", "梅田", "難波", "なんば", "心斎橋", "日本橋", "八尾", "堺", "常翔ホール", "ちゃやまち", "BIGCAT", "Zepp Osaka", "ジョーシン", "アリオ八尾"],
    "兵庫": ["兵庫", "神戸", "西宮", "ワールド記念ホール", "ポートオアシス"],
    "京都": ["京都", "ロームシアター", "みやこめっせ"],
    "福井": ["福井", "フェニックス・プラザ"],
    "新潟": ["新潟", "朱鷺メッセ"],
    "宮城": ["宮城", "仙台", "EBeanS"],
    "広島": ["広島", "福山"],
    "岡山": ["岡山"],
    "山口": ["山口", "宇部"],
    "徳島": ["徳島", "あすたむらんど"],
    "福岡": ["福岡", "北九州", "小倉", "あるあるCity", "サンパレス", "ららぽーと福岡"],
    "佐賀": ["佐賀", "唐津", "SAGAアリーナ"],
    "上海": ["上海", "梅赛德斯", "静安", "星在", "万代南梦宫", "浅水湾", "国家会展中心", "智慧湾", "瓦肆"],
    "広州": ["広州", "广州", "保利世貿"],
    "香港": ["香港", "P'Artiste", "香港會議展覽中心", "旺角"],
}

def guess_prefecture(venue: str) -> str:
    if not venue or "ライブビューイング" in venue or "国内外各所" in venue:
        return "LV/配信"
    for pref, keywords in PREF_KEYWORDS.items():
        if any(k in venue for k in keywords):
            return pref
    return "その他"

def fetch_event_detail_cast(ev_id: str) -> list:
    """精准抓取独立活动页声优，外科手术式剔除页脚推荐栏"""
    url = f"https://www.eventernote.com/events/{ev_id}"
    try:
        r = requests.get(url, headers=HEADERS, timeout=15)
        if r.status_code != 200:
            return []
        soup = BeautifulSoup(r.text, "html5lib")
        for tag in soup.select("header, footer, nav, aside, .gb_header, .gb_footer, #header, #footer"):
            tag.decompose()
        for a in soup.find_all("a"):
            txt = a.get_text(strip=True)
            if txt in ("人気の声優/アーティストランキング", "水樹奈々のイベント", "声優/アーティストを探す"):
                parent_ul = a.find_parent("ul")
                if parent_ul:
                    parent_ul.decompose()
        cast = []
        for a in soup.select('a[href*="/actors/"]'):
            href = a.get("href", "")
            if not re.search(r"/actors/[^/]+/\d+", href):
                continue
            name = a.get_text(strip=True)
            if not name or name.endswith("のイベント") or "声優/アーティスト" in name:
                continue
            if name not in cast:
                cast.append(name)
        return cast
    except Exception:
        return []

def clean_wiki_text(text: str) -> str:
    text = re.sub(r"\[[^\]]*\]", "", text)
    text = re.sub(r"（[^）]*）|\([^)]*\)", "", text)
    text = text.split("\n")[0].strip()
    return text.strip(" ・,、")

def _parse_wiki_page(page_title: str) -> dict:
    res = {"agency": "", "official_url": "", "twitter": "", "wiki_url": f"https://ja.wikipedia.org/wiki/{quote(page_title)}"}
    try:
        r = requests.get(
            "https://ja.wikipedia.org/w/api.php",
            params={"action": "parse", "page": page_title, "prop": "text", "format": "json", "redirects": 1},
            headers=WIKI_HEADERS,
            timeout=12
        )
        data = r.json()
        if "error" in data:
            return res
        soup = BeautifulSoup(data["parse"]["text"]["*"], "html5lib")
        infobox = soup.select_one("table.infobox")
        if infobox:
            for tr in infobox.select("tr"):
                th, td = tr.find("th"), tr.find("td")
                if not th or not td:
                    continue
                label = th.get_text(strip=True)
                if "事務所" in label or label == "所属":
                    agency = clean_wiki_text(td.get_text("\n", strip=True))
                    if agency and len(agency) <= 30:
                        res["agency"] = agency
                elif "公式" in label or "プロフィール" in label or "サイト" in label:
                    a = td.find("a", href=True)
                    if a and a["href"].startswith("http"):
                        res["official_url"] = a["href"]

        reserved = {"share", "intent", "home", "search", "hashtag", "i", "explore", "tos", "privacy"}
        for a in soup.find_all("a", href=True):
            m = re.match(r"^https?://(?:www\.|mobile\.)?(?:twitter\.com|x\.com)/([A-Za-z0-9_]{1,15})(?:[/?#]|$)", a["href"])
            if m and m.group(1).lower() not in reserved:
                res["twitter"] = m.group(1)
                break
    except Exception:
        pass
    return res

def fetch_wiki_actor_info(name: str) -> dict:
    clean_name = name.replace(" ", "").replace(" ", "")
    # 1. 先查原名；若无事务所（例如遇到消歧义页），自动再查「原名 (声優)」
    res = _parse_wiki_page(clean_name)
    if not res["agency"]:
        res_va = _parse_wiki_page(f"{clean_name} (声優)")
        if res_va["agency"] or res_va["twitter"] or res_va["official_url"]:
            res = res_va

    info = {
        "agency": res["agency"],
        "official_url": res["official_url"],
        "twitter": res["twitter"],
        "wiki_url": res["wiki_url"],
        "avatar": "",
        "wiki_v4": True
    }

    # 应用手动覆盖项
    if clean_name in MANUAL_OVERRIDES:
        info.update(MANUAL_OVERRIDES[clean_name])
    return info

def try_download_avatar(name: str, official_url: str, twitter_handle: str = "") -> str:
    os.makedirs(AVATAR_DIR, exist_ok=True)
    safe_name = re.sub(r'[\\/:*?"<>|]', "_", name.replace(" ", ""))
    local_path = f"{AVATAR_DIR}/{safe_name}.jpg"
    if os.path.exists(local_path) and os.path.getsize(local_path) > 2000:
        return local_path

    # 1. 优先尝试事务所官网公式照
    if official_url and official_url.startswith("http"):
        try:
            r = requests.get(official_url, headers=HEADERS, timeout=10)
            if r.status_code == 200:
                soup = BeautifulSoup(r.text, "html5lib")
                img_url = ""
                og = soup.find("meta", property="og:image")
                if og and og.get("content"):
                    cand = urljoin(official_url, og["content"])
                    if not any(b in cand.lower() for b in ["logo", "ogp_default", "noimage", "banner", "icon"]):
                        img_url = cand
                if not img_url:
                    for img in soup.find_all("img", src=True):
                        src = urljoin(official_url, img["src"])
                        low = src.lower()
                        if any(b in low for b in ["logo", "icon", "btn", "nav", "header", "footer", "banner", ".svg", ".gif"]):
                            continue
                        if any(g in low for g in ["profile", "talent", "actor", "cast", "photo", "portrait", "uploads", "member"]):
                            img_url = src
                            break
                if img_url:
                    img_r = requests.get(img_url, headers={**HEADERS, "Referer": official_url}, timeout=10)
                    if img_r.status_code == 200 and len(img_r.content) > 4000 and "image" in img_r.headers.get("Content-Type", ""):
                        with open(local_path, "wb") as f:
                            f.write(img_r.content)
                        return local_path
        except Exception:
            pass

    # 2. 官网抓不到时，自动兜底抓 X (Twitter) 高清头像
    if twitter_handle:
        tw_urls = []
        try:
            fx = requests.get(f"https://api.fxtwitter.com/{twitter_handle}", headers=HEADERS, timeout=10)
            if fx.status_code == 200:
                av = fx.json().get("user", {}).get("avatar_url", "")
                if av:
                    tw_urls.append(av.replace("_normal.", "_400x400."))
        except Exception:
            pass
        tw_urls.append(f"https://unavatar.io/x/{twitter_handle}")

        for u in tw_urls:
            try:
                img_r = requests.get(u, headers=HEADERS, timeout=10)
                if img_r.status_code == 200 and len(img_r.content) > 3000 and "image" in img_r.headers.get("Content-Type", ""):
                    with open(local_path, "wb") as f:
                        f.write(img_r.content)
                    return local_path
            except Exception:
                continue

    return ""

def fetch_events():
    print(f"1/3 正在抓取 Eventernote [{USERNAME}] 的活动列表...")
    raw_events = []
    seen_ids = set()

    for page in range(1, 60):
        resp = requests.get(f"{BASE_URL}?page={page}", headers=HEADERS, timeout=30)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html5lib")
        ul = soup.select_one("div.gb_event_list > ul")
        if not ul:
            break
        items = ul.find_all("li", class_="clearfix", recursive=False)
        if not items:
            break

        new_in_page = 0
        reached_min_year = False
        for li in items:
            ev_div = li.find("div", class_="event", recursive=False)
            if not ev_div:
                continue
            title_a = ev_div.select_one('h4 a[href*="/events/"]')
            if not title_a:
                continue
            m_id = re.search(r"/events/(\d+)", title_a.get("href", ""))
            if not m_id:
                continue
            ev_id = m_id.group(1)
            if ev_id in seen_ids:
                continue

            date_div = li.find("div", class_="date", recursive=False)
            m_date = re.search(r"(\d{4}-\d{2}-\d{2})", date_div.get_text(" ", strip=True) if date_div else "")
            if not m_date:
                continue
            date_str = m_date.group(1)
            if int(date_str[:4]) < MIN_YEAR:
                reached_min_year = True
                continue

            place_div = ev_div.find("div", class_="place", recursive=False)
            place_a = place_div.find("a") if place_div else None
            venue = place_a.get_text(strip=True) if place_a else "会場未定"

            seen_ids.add(ev_id)
            new_in_page += 1
            raw_events.append({
                "id": ev_id,
                "date": date_str,
                "title": title_a.get_text(strip=True),
                "venue": venue,
                "prefecture": guess_prefecture(venue),
                "url": f"https://www.eventernote.com/events/{ev_id}"
            })

        if new_in_page == 0 or reached_min_year:
            break
        time.sleep(0.2)

    print(f"共找到 {len(raw_events)} 场活动。")

    # 2/3 读取活动缓存，只抓新增或为空的活动详情页
    events_cache = {}
    if os.path.exists(EVENTS_CACHE_FILE):
        try:
            with open(EVENTS_CACHE_FILE, "r", encoding="utf-8") as f:
                events_cache = json.load(f)
        except Exception:
            events_cache = {}

    missing_ids = [ev["id"] for ev in raw_events if not events_cache.get(ev["id"])]
    print(f"2/3 正在抓取独立活动页声优名单（需抓取 {len(missing_ids)} 场，已缓存 {len(raw_events) - len(missing_ids)} 场）...")

    if missing_ids:
        done = 0
        with ThreadPoolExecutor(max_workers=5) as executor:
            future_map = {executor.submit(fetch_event_detail_cast, eid): eid for eid in missing_ids}
            for fut in as_completed(future_map):
                eid = future_map[fut]
                events_cache[eid] = fut.result()
                done += 1
                if done % 50 == 0 or done == len(missing_ids):
                    print(f"  进度：{done}/{len(missing_ids)}")

        with open(EVENTS_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(events_cache, f, ensure_ascii=False, indent=2)

    actor_counter = Counter()
    events = []
    for ev in raw_events:
        cast = events_cache.get(ev["id"], [])
        for name in cast:
            actor_counter[name] += 1
        ev["cast"] = cast
        events.append(ev)

    events.sort(key=lambda x: x["date"], reverse=True)

    # 3/3 增量查询维基百科（含自动消歧义 + X头像兜底）
    actors_cache = {}
    if os.path.exists(ACTORS_CACHE_FILE):
        try:
            with open(ACTORS_CACHE_FILE, "r", encoding="utf-8") as f:
                actors_cache = json.load(f)
        except Exception:
            actors_cache = {}

    actors_cache = {k: v for k, v in actors_cache.items() if k in actor_counter}

    queried = 0
    for name, cnt in actor_counter.most_common():
        cached = actors_cache.get(name)
        need_update = (not cached) or (
            not cached.get("wiki_v4") and (not cached.get("agency") or not cached.get("avatar"))
        )
        if need_update and queried < 60:
            info = fetch_wiki_actor_info(name)
            if cached:
                if not info["agency"] and cached.get("agency"):
                    info["agency"] = cached["agency"]
                if cached.get("avatar"):
                    info["avatar"] = cached["avatar"]
            if not info["avatar"]:
                info["avatar"] = try_download_avatar(name, info["official_url"], info.get("twitter", ""))
            actors_cache[name] = info
            queried += 1
            time.sleep(0.2)

    with open(ACTORS_CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(actors_cache, f, ensure_ascii=False, indent=2)

    output = {
        "updatedAt": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "user": USERNAME,
        "total": len(events),
        "actors": actors_cache,
        "events": events
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"\n全部完成！共 {len(events)} 场活动，本次新查/补全维基 {queried} 人。")
    print("声优场次 TOP 10 校验：")
    for name, cnt in actor_counter.most_common(10):
        ag = actors_cache.get(name, {}).get("agency", "未查询")
        av = "有头像" if actors_cache.get(name, {}).get("avatar") else "无头像"
        print(f"  - {name} ({ag} / {av}): {cnt} 场")

if __name__ == "__main__":
    fetch_events()
