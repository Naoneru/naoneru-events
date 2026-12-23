import json
import re
from collections import Counter
from datetime import datetime
import requests
from bs4 import BeautifulSoup

USERNAME = "Naoneru"
MIN_YEAR = 2016
URL = f"https://www.eventernote.com/users/{USERNAME}/events?limit=10000"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}

PREF_KEYWORDS = {
    "東京": ["東京", "新宿", "渋谷", "池袋", "秋葉原", "有明", "お台場", "科学技術館", "サイエンスホール", "武道館", "中野", "恵比寿", "浜離宮", "有楽町", "大手町", "神田", "赤坂", "六本木", "品川", "銀座", "豊洲", "日比谷", "代官山", "高田馬場", "三鷹", "下北沢", "浅草", "雷5656", "星陵", "全電通", "二子玉川", "光が丘", "羽田", "明治大学", "中央大学", "学習院", "専修大学", "高千穂大学", "多摩", "聖蹟桜ヶ丘", "錦糸町", "上野", "一ツ橋"],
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
    print(f"正在抓取 Eventernote 用户 [{USERNAME}] 的全部活动...")
    resp = requests.get(URL, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    raw_html = resp.text

    # 截取活动列表主体，避免抓到侧边栏或页脚
    start_idx = raw_html.find('class="gb_event_list')
    if start_idx == -1:
        raise RuntimeError("未找到 gb_event_list 区域")
    body_html = raw_html[start_idx:]

    # 物理切分每一场活动，彻底杜绝未闭合标签导致的声优串场
    chunks = re.split(r'<li[^>]*class="[^"]*clearfix[^"]*"[^>]*>', body_html)[1:]

    events = []
    seen_ids = set()
    actor_counter = Counter()

    for chunk in chunks:
        # 防止最后一个 chunk 包含页面底部无关内容
        end_pos = chunk.find('<div class="gb_pager')
        if end_pos != -1:
            chunk = chunk[:end_pos]

        soup = BeautifulSoup(chunk, "html.parser")

        title_a = soup.select_one('div.event h4 a[href*="/events/"]')
        if not title_a:
            continue

        href = title_a.get("href", "")
        m_id = re.search(r"/events/(\d+)", href)
        if not m_id:
            continue
        ev_id = m_id.group(1)
        if ev_id in seen_ids:
            continue

        date_div = soup.select_one("div.date")
        date_text = date_div.get_text(" ", strip=True) if date_div else ""
        m_date = re.search(r"(\d{4}-\d{2}-\d{2})", date_text)
        if not m_date:
            continue
        date_str = m_date.group(1)

        if int(date_str[:4]) < MIN_YEAR:
            continue

        title = title_a.get_text(strip=True)

        place_a = soup.select_one('div.place a')
        venue = place_a.get_text(strip=True) if place_a else "会場未定"

        # 严格只提取当前碎片内 div.actor 下的 /actors/ 链接
        cast = []
        for a in soup.select('div.actor a[href*="/actors/"]'):
            name = a.get_text(strip=True)
            if name and name not in cast:
                cast.append(name)
                actor_counter[name] += 1

        seen_ids.add(ev_id)
        events.append({
            "id": ev_id,
            "date": date_str,
            "title": title,
            "venue": venue,
            "prefecture": guess_prefecture(venue),
            "cast": cast,
            "url": f"https://www.eventernote.com/events/{ev_id}"
        })

    events.sort(key=lambda x: x["date"], reverse=True)

    output = {
        "updatedAt": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "user": USERNAME,
        "total": len(events),
        "events": events
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"抓取完成！共获取 {len(events)} 场活动（{MIN_YEAR}年至今）")
    print("声优场次 TOP 10 校验：")
    for name, cnt in actor_counter.most_common(10):
        print(f"  - {name}: {cnt} 场")

if __name__ == "__main__":
    fetch_events()
