#!/usr/bin/env python3
"""楽天市場の商品検索APIで ❷（ジャンルの商品数）と ❸（料率×レビュー件数の上位）を実データで出す。

準備（README「楽天APIの準備」参照）:
  export RAKUTEN_APP_ID=...        # 楽天ウェブサービスのアプリID
  export RAKUTEN_AFFILIATE_ID=...  # 楽天アフィリエイトID（付けると affiliateUrl が返る）
  export RAKUTEN_ACCESS_KEY=...    # 新しいAPI基盤でアクセスキーが必要な場合のみ
  export RAKUTEN_ENDPOINT=...      # エンドポイントが変わっていたら上書き

使い方:
  python3 tools/rakuten.py genres            # ❷ ジャンルごとの商品数（多い順）
  python3 tools/rakuten.py pick              # ❸ 選定ルールに合う商品の上位
  python3 tools/rakuten.py pick --keyword "白髪 トリートメント"   # 1キーワードだけ
  python3 tools/rakuten.py pick --replace P04  # ❾ P04 と同じ悩みで入れ替え候補を出す
"""
import argparse
import csv
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENDPOINT = os.environ.get(
    "RAKUTEN_ENDPOINT",
    "https://app.rakuten.co.jp/services/api/IchibaItem/Search/20220601",
)

# ❷ ジャンル → 悩みを表す検索キーワード（❶の悩みから）
GENRES = {
    "美容・コスメ": ["白髪 トリートメント", "シミ 美容液", "毛穴 美容液", "ニキビ 化粧水", "スカルプ シャンプー"],
    "インナー・下着": ["ナイトブラ", "吸水ショーツ", "着圧ソックス 夜用", "ノンワイヤーブラ", "骨盤ショーツ"],
    "ダイエット・健康": ["機能性表示食品 お腹の脂肪", "姿勢 サポート クッション", "置き換え ダイエット", "ホットアイマスク"],
    "バッグ・小物": ["完全遮光 日傘", "晴雨兼用 日傘 折りたたみ"],
    "美容家電": ["ドライヤー 大風量", "家庭用 脱毛器", "美顔器"],
    "寝具": ["枕 高さ調整", "マットレス 体圧分散"],
    "食品": ["冷凍弁当", "ミールキット"],
    "靴": ["パンプス 痛くない", "インソール 外反母趾"],
    "日用品": ["部屋干し 洗剤", "ホワイトニング 歯磨き粉", "入浴剤"],
}

# ❸ 選定ルール
RULE = dict(min_rate=4.0, min_reviews=1000, min_avg=4.0, min_price=2000, max_price=30000)

# ❸ の各商品の検索キーワード（入れ替え候補探しに使う）
PRODUCT_KEYWORDS = {
    "P01": "白髪 カラートリートメント", "P02": "ナイトブラ", "P03": "吸水ショーツ",
    "P04": "着圧ソックス 夜用", "P05": "シミ 美容液 医薬部外品", "P06": "完全遮光 日傘",
    "P07": "ドライヤー 大風量", "P08": "姿勢 サポート クッション", "P09": "枕 高さ調整",
    "P10": "機能性表示食品 お腹の脂肪",
}


def api(**params):
    app_id = os.environ.get("RAKUTEN_APP_ID")
    if not app_id:
        sys.exit("RAKUTEN_APP_ID が設定されていません（README「楽天APIの準備」）")
    q = {"format": "json", "formatVersion": 2, "applicationId": app_id, **params}
    if os.environ.get("RAKUTEN_AFFILIATE_ID"):
        q["affiliateId"] = os.environ["RAKUTEN_AFFILIATE_ID"]
    if os.environ.get("RAKUTEN_ACCESS_KEY"):
        q["accessKey"] = os.environ["RAKUTEN_ACCESS_KEY"]
    url = ENDPOINT + "?" + urllib.parse.urlencode(q)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=20) as r:
                time.sleep(1.1)  # 1秒に1回までの制限
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 3:
                time.sleep(2 ** attempt)
                continue
            sys.exit(f"楽天APIエラー {e.code}: {e.read().decode()[:300]}")
        except urllib.error.URLError as e:
            sys.exit(f"楽天APIに接続できません: {e.reason}（ネットワーク設定で app.rakuten.co.jp を許可してください）")


def cmd_genres(_):
    rows = []
    for genre, kws in GENRES.items():
        total = 0
        for kw in kws:
            total += api(keyword=kw, hits=1).get("count", 0)
        rows.append((genre, total, kws))
    rows.sort(key=lambda r: -r[1])
    print("| 順位 | ジャンル | 商品数（悩みキーワードの合計） |")
    print("|---|---|---|")
    for i, (g, n, _) in enumerate(rows, 1):
        print(f"| {i} | {g} | {n:,} |")


def score(it):
    # 1件あたりの報酬 × 売れやすさ（レビュー件数）
    return it["itemPrice"] * it["affiliateRate"] / 100 * math.log10(it["reviewCount"] + 1) * it["reviewAverage"]


def search_candidates(keyword, n=5):
    items = []
    for page in (1, 2):
        data = api(keyword=keyword, sort="-reviewCount", hits=30, page=page,
                   minPrice=RULE["min_price"], maxPrice=RULE["max_price"])
        items += data.get("Items", [])
    ok = [it for it in items
          if it.get("affiliateRate", 0) >= RULE["min_rate"]
          and it.get("reviewCount", 0) >= RULE["min_reviews"]
          and it.get("reviewAverage", 0) >= RULE["min_avg"]]
    ok.sort(key=score, reverse=True)
    return ok[:n]


def show(keyword, items):
    print(f"\n## {keyword}")
    if not items:
        print("（ルールに合う商品なし：料率4%以上・レビュー1,000件以上・★4.0以上・2,000〜30,000円）")
    for it in items:
        reward = it["itemPrice"] * it["affiliateRate"] / 100
        print(f"- {it['itemName'][:60]}\n  {it['itemPrice']:,}円 / 料率{it['affiliateRate']}%（1件{reward:,.0f}円）"
              f" / レビュー{it['reviewCount']:,}件 ★{it['reviewAverage']} / {it['shopName']}\n  {it.get('affiliateUrl') or it['itemUrl']}")


def cmd_pick(a):
    if a.replace:
        products = {r["id"]: r for r in csv.DictReader(open(ROOT / "data/products.csv", encoding="utf-8"))}
        cur = products.get(a.replace)
        if not cur:
            sys.exit(f"{a.replace} は data/products.csv にありません")
        kw = PRODUCT_KEYWORDS.get(a.replace, cur["name"])
        items = [it for it in search_candidates(kw, 10) if cur["name"][:6] not in it["itemName"]]
        print(f"{a.replace}（{cur['name']}）の入れ替え候補。悩み：{cur['target']}")
        show(kw, items[:5])
        return
    kws = [a.keyword] if a.keyword else list(PRODUCT_KEYWORDS.values())
    for kw in kws:
        show(kw, search_candidates(kw, a.n))


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("genres")
    pk = sub.add_parser("pick")
    pk.add_argument("--keyword")
    pk.add_argument("--replace", help="入れ替える商品ID（例 P04）")
    pk.add_argument("-n", type=int, default=3)
    a = p.parse_args()
    {"genres": cmd_genres, "pick": cmd_pick}[a.cmd](a)


if __name__ == "__main__":
    main()
