import json
import re
import time
from collections import Counter
from datetime import datetime
import requests
from bs4 import BeautifulSoup

USERNAME = "Naoneru"
MIN_YEAR = 2016
BASE_URL = f"https://www.eventernote.com/users/{USERNAME}/events"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "ja,en-US;q=0.9,en;q=0.8"
}

PREF_KEYWORDS = {
    "東京": ["東京", "新宿", "渋谷", "池袋", "秋葉原", "有明", "お台場", "科学技術館", "サイエンスホール", "武道館", "中野", "恵比寿", "浜離宮", "有楽町", "大手町", "神田", "赤坂", "六本木", "品川", "銀座", "豊洲", "日比谷", "代官山", "高田馬場", "三鷹", "下北沢", "浅草", "雷5656", "星陵", "全電通", "二子玉川", "光が丘", "羽田", "明治大学", "中央大学", "学習院", "専修大学", "高千穂大学", "多摩", "聖蹟桜ヶ丘", "錦糸町", "上野", "一ツ橋", "文化放送", "メディアプラス"],
    "神奈川": ["神奈川", "横浜", "川崎", "パシフィコ", "Kアリーナ", "カルッツ", "チネチッタ", "クラブチッタ", "赤レンガ", "ブルク13", "新都市ホール", "はまぎん"],
    "埼玉": ["埼玉", "さいたま", "所沢", "ベルーナ", "西武ドーム", "大宮", "川越", "三郷", "サクラタウン"],
    "千葉": ["千葉", "幕張", "船橋", "中山競馬場"],
    "群馬": ["群馬", "前橋", "高崎", "グリーンドーム"],
    "栃木": ["栃木", "宇都宮", "オリオンスクエア"],
    "茨城": ["茨城", "大洗"],
    "静岡": ["静岡", "七間町", "清水テルサ", "グランシップ"],
    "愛知": ["愛知", "名古屋", "栄", "ダイアモンドホール", "ナディアパーク", "ブロッサ"],
    "大阪": ["大阪", "梅田", "難波", "なんば", "心斎橋", "日本橋", "八尾", "堺", "常翔ホール", "ちゃやまち", "BIGCAT", "Zepp Osaka"],
    "兵庫": ["兵庫", "神戸", "西宮", "ワールド記念ホール"],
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

def fetch_events():
    print(f"正在按正常分页抓取 Eventernote 用户 [{USERNAME}] 的全部活动...")
    events = []
    seen_ids = set()
    actor_counter = Counter()

    for page in range(1, 60):
        url = f"{BASE_URL}?page={page}"
        resp = requests.get(url, headers=HEADERS, timeout=30)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")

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
            date_text = date_div.get_text(" ", strip=True) if date_div else ""
            m_date = re.search(r"(\d{4}-\d{2}-\d{2})", date_text)
            if not m_date:
                continue
            date_str = m_date.group(1)

            if int(date_str[:4]) < MIN_YEAR:
                reached_min_year = True
                continue

            title = title_a.get_text(strip=True)
            place_div = ev_div.find("div", class_="place", recursive=False)
            place_a = place_div.find("a") if place_div else None
            venue = place_a.get_text(strip=True) if place_a else "会場未定"

            cast = []
            actor_div = ev_div.find("div", class_="actor", recursive=False)
            if actor_div:
                for a in actor_div.select('a[href*="/actors/"]'):
                    name = a.get_text(strip=True)
                    if name and name not in cast:
                        cast.append(name)
                        actor_counter[name] += 1

            seen_ids.add(ev_id)
            new_in_page += 1
            events.append({
                "id": ev_id,
                "date": date_str,
                "title": title,
                "venue": venue,
                "prefecture": guess_prefecture(venue),
                "cast": cast,
                "url": f"https://www.eventernote.com/events/{ev_id}"
            })

        print(f"第 {page} 页抓取完成：新增 {new_in_page} 场（累计 {len(events)} 场）")
        if new_in_page == 0 or reached_min_year:
            break
        time.sleep(0.3)

    events.sort(key=lambda x: x["date"], reverse=True)

    output = {
        "updatedAt": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "user": USERNAME,
        "total": len(events),
        "events": events
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"\n全部抓取完成！共 {len(events)} 场活动（{MIN_YEAR}年至今）")
    print("声优场次 TOP 10 校验：")
    for name, cnt in actor_counter.most_common(10):
        print(f"  - {name}: {cnt} 场")

if __name__ == "__main__":
    fetch_events()
