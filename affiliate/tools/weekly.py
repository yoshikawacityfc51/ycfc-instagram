#!/usr/bin/env python3
"""日曜の夜に1回：❽ 分析 ／ ❾ 入れ替え の数字の下ごしらえ。

  python3 tools/weekly.py            # 直近7日の投稿と売上で weekly/YYYY-MM-DD.md を作る
  python3 tools/weekly.py --date 2026-11-22

入力:
  data/posts_log.csv  … 投稿ごとの数字（Threadsのインサイトから写す）
  data/sales_log.csv  … 楽天アフィリエイトの成果レポート（商品ごと・週ごと）
  data/products.csv   … ❸の商品リスト

出力の weekly/*.md を Claude に貼って「❽〜❿をやって」と言えば、共通点3つ・入れ替え・来週のテーマ10個まで出る。
"""
import argparse
import csv
import datetime as dt
import statistics
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CUT_DAYS = 21  # 売れない商品は3週間で切る


def read(name):
    p = ROOT / "data" / name
    if not p.exists():
        return []
    return [r for r in csv.DictReader(open(p, encoding="utf-8")) if any(r.values())]


def num(v):
    try:
        return float(str(v).replace(",", "") or 0)
    except ValueError:
        return 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=dt.date.today().isoformat())
    a = ap.parse_args()
    end = dt.date.fromisoformat(a.date)
    start = end - dt.timedelta(days=6)
    out = [f"# 週次レポート {start}〜{end}\n"]

    # ❽ 投稿の分析
    posts = [r for r in read("posts_log.csv") if start.isoformat() <= r["date"] <= end.isoformat()]
    out.append("## ❽ 今週の投稿（伸びた順）\n")
    if posts:
        for r in posts:
            v = num(r["views"])
            eng = num(r["likes"]) + num(r["replies"]) * 3 + num(r["reposts"]) * 3
            r["_eng"] = eng / v * 100 if v else 0
            r["_ctr"] = num(r["clicks"]) / v * 100 if v else 0
        posts.sort(key=lambda r: num(r["views"]), reverse=True)
        out.append("| 日付 | 投稿 | 商品 | 1行目の型 | 表示 | 反応率% | クリック率% | 1行目 |")
        out.append("|---|---|---|---|---|---|---|---|")
        for r in posts:
            out.append(f"| {r['date']} | {r['post_id']} | {r['product_id']} | {r['hook_type']} | {int(num(r['views'])):,} "
                       f"| {r['_eng']:.1f} | {r['_ctr']:.2f} | {r['first_line']} |")
        med = statistics.median(num(r["views"]) for r in posts)
        top = [r for r in posts if num(r["views"]) > med]
        out.append(f"\n表示の中央値：{med:,.0f}。中央値より上＝伸びた投稿（{len(top)}本）\n")

        def by(key):
            g = defaultdict(list)
            for r in posts:
                g[r[key] or "-"].append(num(r["views"]))
            return sorted(((k, statistics.mean(v), len(v)) for k, v in g.items()), key=lambda x: -x[1])

        for key, label in [("hook_type", "1行目の型"), ("product_id", "商品"), ("time", "投稿時間")]:
            out.append(f"**{label}別の平均表示**：" + " / ".join(f"{k} {m:,.0f}（{n}本）" for k, m, n in by(key)))
            out.append("")
        lens = [(len(r["first_line"]), num(r["views"])) for r in posts if r.get("first_line")]
        if lens:
            short = [v for l, v in lens if l <= 20]
            long_ = [v for l, v in lens if l > 20]
            if short and long_:
                out.append(f"**1行目の長さ**：20字以内 平均{statistics.mean(short):,.0f} / 21字以上 平均{statistics.mean(long_):,.0f}\n")
    else:
        out.append("data/posts_log.csv に今週の行がありません。\n")

    # ❾ 売上と入れ替え
    out.append("## ❾ 商品ごとの売上（累計）と入れ替え判定\n")
    products = read("products.csv")
    sales = read("sales_log.csv")
    agg = defaultdict(lambda: {"clicks": 0, "orders": 0, "reward": 0})
    week = defaultdict(lambda: {"clicks": 0, "orders": 0, "reward": 0})
    for s in sales:
        for k in ("clicks", "orders", "reward"):
            agg[s["product_id"]][k] += num(s[k])
            if start.isoformat() <= s["week_start"] <= end.isoformat():
                week[s["product_id"]][k] += num(s[k])
    out.append("| ID | 商品 | 初投稿からの日数 | 今週 注文/報酬 | 累計 クリック/注文/報酬 | 判定 |")
    out.append("|---|---|---|---|---|---|")
    first_post = {}
    for r in read("posts_log.csv"):
        if r.get("product_id") and r.get("date"):
            first_post[r["product_id"]] = min(first_post.get(r["product_id"], r["date"]), r["date"])
    total = 0
    for p in products:
        if p.get("status") != "active":
            continue
        fp = first_post.get(p["id"])
        days = (end - dt.date.fromisoformat(fp)).days if fp else 0
        t, w = agg[p["id"]], week[p["id"]]
        total += w["reward"]
        if not fp:
            verdict = "⚪ まだ投稿していない"
        elif t["orders"] == 0 and days >= CUT_DAYS:
            verdict = "🔴 入れ替え（3週間売れていない）"
        elif t["orders"] == 0 and t["clicks"] >= 50:
            verdict = "🟡 クリックはあるのに売れない→商品か価格を見直す"
        elif t["orders"] == 0:
            verdict = f"⏳ 様子見（あと{max(CUT_DAYS - days, 0)}日）"
        else:
            verdict = "🟢 続ける"
        out.append(f"| {p['id']} | {p['name'][:20]} | {days} | {int(w['orders'])}件 / {int(w['reward']):,}円 "
                   f"| {int(t['clicks'])} / {int(t['orders'])} / {int(t['reward']):,}円 | {verdict} |")
    out.append(f"\n**今週の報酬合計：{int(total):,}円**（月30万円ペースは週およそ70,000円）\n")
    out.append("🔴 の商品は `python3 tools/rakuten.py pick --replace P0X` で入れ替え候補を出す。\n")

    out.append("## ❿ 来週\nこのファイルを Claude に貼って `prompts.md` の❽〜❿を打つ。\n")
    dest = ROOT / "weekly" / f"{end.isoformat()}.md"
    dest.write_text("\n".join(out), encoding="utf-8")
    print(f"作成：{dest.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
