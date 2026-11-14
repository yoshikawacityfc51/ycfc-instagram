#!/usr/bin/env python3
"""❼ チェック：投稿の中から「AIっぽい言い回し」「凍結・規制されやすい言葉」を探す。

使い方:
  python3 tools/check.py                    # 05_投稿30本.md をチェック
  python3 tools/check.py today.md           # 好きなファイルをチェック
  python3 tools/check.py --strict           # 【確認】の残りもエラーとして扱う（予約前に使う）

投稿ファイルの形（05_投稿30本.md と同じ）:
  ## A01 ｜ ... 見出しで1本
  [1] [2] [3] でスレを分ける
終了コード: 直すべき指摘があれば 1、なければ 0
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# (見つける言葉 または 正規表現, 理由, 書き換え案)
AI_PHRASES = [
    (r"いかがでしたか", "まとめ記事っぽい", "消す"),
    (r"ではないでしょうか", "AI・ブログ調", "「〜だと思う」"),
    (r"と言えるでしょう", "AI調", "「〜だと思う」"),
    (r"ことが大切です|ことが重要です", "説教っぽいAI調", "「〜するといい」"),
    (r"について(解説|ご紹介)します", "記事の導入っぽい", "消して本題から入る"),
    (r"徹底(解説|比較|調査)", "まとめ記事っぽい", "消す"),
    (r"結論から言うと|結論から申し上げますと", "テンプレ導入", "結論をそのまま書く"),
    (r"ぜひ(試して|チェック|参考)", "宣伝っぽい", "「合いそうな人は」"),
    (r"必見", "宣伝っぽい", "消す"),
    (r"(さまざま|様々)な", "ぼかした言い方", "具体的に書く"),
    (r"多くの(方|人)が", "ぼかした言い方", "「レビューで多かったのは」"),
    (r"〜?することができます", "回りくどい", "「〜できる」"),
    (r"一方で|さらに言えば|加えて", "論文・AI調の接続詞", "消すか「でも」"),
    (r"魅力(的)?です", "AI調", "何がいいかを具体的に"),
    (r"([！!]){2,}", "！の連続", "！は1つまで、できれば0"),
    (r"[✨🌟💡🔥👉✅]", "AIが多用しがちな絵文字", "消す"),
    (r"^・.*：", "見出し付き箇条書き（AIっぽい）", "普通の文に"),
    (r"まとめると|要するに", "まとめ調", "消す"),
    (r"です。|ます。", "敬語（このアカウントはタメ口）", "常体に揃える"),
]

# 凍結・表示制限・規制（薬機法・景表法・ステマ規制）に引っかかりやすい言葉
RISK_WORDS = [
    # SNSのスパム判定に引っかかりやすい
    (r"稼げる|稼ぐ方法|月収|不労所得|副業で", "スパム・情報商材っぽい", "使わない"),
    (r"プロフ(ィール)?のリンク|プロフから|リンクはプロフ", "誘導ワード（表示制限されやすい）", "3スレ目に直接リンク"),
    (r"DMください|DMで|コメントで「", "誘導ワード", "使わない"),
    (r"拡散希望|RT希望|フォロー(して|お願い)", "スパム判定されやすい", "使わない"),
    (r"今だけ|限定\d+名|残りわずか|在庫限り", "煽り（景表法・スパム）", "事実ならセール期間を具体的に"),
    (r"最安値|業界(No\.?1|一位|1位)|日本一", "根拠のない最上級表現（景表法）", "根拠を書くか消す"),
    (r"絶対|必ず|100%|確実に", "断定（景表法）", "「〜という声が多い」"),
    # 薬機法（化粧品・健康食品・雑貨で言えないこと）
    (r"治る|治す|治った|完治|改善する", "医薬品的な効能（薬機法）", "「〜が気にならなくなった（個人の感想）」"),
    (r"(シミ|しみ|そばかす|毛穴|白髪|たるみ|シワ|しわ)が(消える|消えた|なくなる|薄くなる)", "効能の言いすぎ（薬機法）", "「防ぐ」「目立たなく見せる」"),
    (r"痩せる|やせる|痩せた|脂肪が落ちる|燃焼", "健康食品の痩身効果（薬機法・健康増進法）", "届出表示どおりに書く"),
    (r"バストアップ|育乳|胸が大きく", "雑貨で言えない効果（薬機法）", "「寝ている間に支える」"),
    (r"矯正(する|される|できる)|骨盤が(戻る|締まる)", "医療機器的な効果（薬機法）", "「姿勢をサポート」"),
    (r"アンチエイジング|若返(る|り)", "化粧品で言えない（薬機法）", "「年齢に応じたケア」"),
    (r"副作用(なし|ゼロ|がない)|安全です", "安全性の保証（薬機法）", "消す"),
    (r"医師(も|が)(推奨|おすすめ)", "医療関係者の推薦（薬機法）", "消す"),
    (r"不眠|うつ|PMSが治", "病名＋効果（薬機法）", "症状でなく悩みとして書く"),
]

LIMIT_PER_THREAD = 500  # Threadsの1投稿の文字数上限


def split_posts(text):
    posts = []
    for block in re.split(r"(?m)^## ", text)[1:]:
        head, _, body = block.partition("\n")
        pid = head.split()[0]
        parts = re.split(r"(?m)^\[(\d)\]\s*$", body)
        threads = {}
        for i in range(1, len(parts) - 1, 2):
            t = re.sub(r"\n-{3,}\s*$", "", parts[i + 1].strip()).strip()
            threads[int(parts[i])] = t
        posts.append((pid, head.strip(), threads))
    return posts


def check(path, strict=False):
    text = Path(path).read_text(encoding="utf-8")
    posts = split_posts(text)
    if not posts:
        print(f"{path}: 投稿が見つかりません（## 見出し と [1][2][3] が必要）")
        return 1
    errors = warns = 0
    for pid, head, threads in posts:
        notes = []
        if 1 not in threads:
            notes.append(("ERR", "[1]", "1スレ目がない", ""))
        all_text = "\n".join(threads.values())
        if "#PR" not in all_text and "＃PR" not in all_text:
            notes.append(("ERR", "-", "#PR がない（ステマ規制）", "3スレ目の最後に #PR"))
        if re.search(r"https?://|\{リンク", threads.get(1, "")):
            notes.append(("ERR", "[1]", "1スレ目にリンク（表示が伸びにくい）", "3スレ目に移す"))
        rep = len(re.findall(r"(声|人)が多かった", all_text))
        if rep >= 2:
            notes.append(("WARN", "-", f"「〜が多かった」が{rep}回（同じ言い回しの繰り返しはAIっぽい）", "1回までにする"))
        tags = re.findall(r"#\S+", all_text)
        if len(tags) > 3:
            notes.append(("WARN", "-", f"ハッシュタグ{len(tags)}個", "#PR＋1個まで"))
        for n, t in sorted(threads.items()):
            if len(t) > LIMIT_PER_THREAD:
                notes.append(("ERR", f"[{n}]", f"{len(t)}字（上限{LIMIT_PER_THREAD}）", "削る"))
            for line in t.splitlines():
                for pat, why, fix in RISK_WORDS:
                    for m in re.finditer(pat, line):
                        # 否定文脈（「〜ではない」「〜じゃない」「NG」）は除外
                        tail = line[m.end():m.end() + 8]
                        if re.match(r"(もの)?(じゃ|では|で)?(ない|なく)|NG", tail):
                            continue
                        notes.append(("ERR", f"[{n}]", f"「{m.group(0)}」{why}", fix))
                for pat, why, fix in AI_PHRASES:
                    for m in re.finditer(pat, line):
                        notes.append(("WARN", f"[{n}]", f"「{m.group(0)}」{why}", fix))
                if "【確認】" in line:
                    lvl = "ERR" if strict else "TODO"
                    notes.append((lvl, f"[{n}]", "【確認】が残っている", "商品ページで事実を確認して外す"))
        if notes:
            print(f"\n■ {head}")
            for lvl, where, msg, fix in notes:
                print(f"  {lvl:4} {where:4} {msg}" + (f" → {fix}" if fix else ""))
                errors += lvl == "ERR"
                warns += lvl == "WARN"
    print(f"\n{len(posts)}本チェック：直す {errors} / 見直す {warns}")
    return 1 if errors else 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    target = args[0] if args else ROOT / "05_投稿30本.md"
    sys.exit(check(target, strict="--strict" in sys.argv))
