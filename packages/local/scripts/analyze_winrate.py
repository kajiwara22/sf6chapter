#!/usr/bin/env python3
"""
ランクマッチ勝率分析スクリプト（改善 PDCA 用）

battlelog_cache.db からランクマッチ（replay_battle_type=1）の勝率を多角的に分析する。
セッション管理・苦手キャラ対策・ウォームアップの効果検証に使用する。

Usage:
    cd packages/local
    .venv/bin/python scripts/analyze_winrate.py

出力:
    1. 全体・月別・直近の勝率推移
    2. 対戦キャラ別勝率（苦手キャラの検出）
    3. LP 差別勝率（同格・格下・格上）
    4. ラウンドスコア分析（1R先取率・フルラウンド率・3R勝率・決まり手）
    5. 時間帯別勝率
    6. 連勝/連敗パターンと連敗後の勝率（チルト検出）
    7. 同一相手との連戦・再戦の勝率
    8. セッション分析（プレイ開始からの試合順と勝率）
"""

import json
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

JST = timezone(timedelta(hours=9))
DB_PATH = Path(__file__).parent.parent / "battlelog_cache.db"

# 分析対象のプレイヤーID（Battlelog の short_id）
ME = 1319673732

# 決まり手（round_results の値）の表示名
FINISHER_NAMES = {
    0: "LOSS", 1: "通常KO", 2: "ChipKO", 3: "TimeUp", 4: "DRAW",
    5: "OD", 6: "SA", 7: "CA", 8: "Perfect",
}


def load_ranked() -> list[dict]:
    """ランクマッチのリプレイデータを読み込む"""
    conn = sqlite3.connect(DB_PATH)
    rows = [
        json.loads(r[0])
        for r in conn.execute("SELECT replay_data FROM replay_cache")
    ]
    return [r for r in rows if r["replay_battle_type"] == 1]


def result_of(replay: dict) -> str:
    """自分視点の勝敗（round_results: 0=LOSS, 4=DRAW, それ以外=WIN）"""
    p1 = replay["player1_info"]
    p2 = replay["player2_info"]
    w1 = sum(1 for v in p1.get("round_results", []) if v > 0 and v != 4)
    w2 = sum(1 for v in p2.get("round_results", []) if v > 0 and v != 4)
    me_is_p1 = p1.get("player", {}).get("short_id") == ME
    if me_is_p1:
        return "win" if w1 > w2 else ("draw" if w1 == w2 else "loss")
    return "win" if w2 > w1 else ("draw" if w1 == w2 else "loss")


def sides_of(replay: dict) -> tuple[dict, dict]:
    """(自分, 相手) の player_info を返す"""
    p1 = replay["player1_info"]
    p2 = replay["player2_info"]
    if p1.get("player", {}).get("short_id") == ME:
        return p1, p2
    return p2, p1


def analyze_overall(ranked: list[dict]) -> None:
    print("=" * 60)
    print("1. 全体・月別・直近の勝率")
    print("=" * 60)
    wins = sum(1 for r in ranked if result_of(r) == "win")
    losses = sum(1 for r in ranked if result_of(r) == "loss")
    print(f"総試合数: {len(ranked)} / {wins}W {losses}L / 勝率 {wins/(wins+losses)*100:.1f}%")

    monthly = defaultdict(lambda: [0, 0])
    for r in ranked:
        m = datetime.fromtimestamp(int(r["uploaded_at"]), tz=JST).strftime("%Y-%m")
        res = result_of(r)
        if res == "win":
            monthly[m][0] += 1
        elif res == "loss":
            monthly[m][1] += 1
    print(f"\n{'月':<10}{'試合':>5}{'勝':>4}{'敗':>4}{'勝率':>7}")
    for m in sorted(monthly):
        w, l = monthly[m]
        print(f"{m:<10}{w+l:>5}{w:>4}{l:>4}{w/(w+l)*100:>6.1f}%")

    now = datetime.now(tz=JST)
    for days in (7, 14, 30):
        cutoff = now - timedelta(days=days)
        recent = [
            r for r in ranked
            if datetime.fromtimestamp(int(r["uploaded_at"]), tz=JST) >= cutoff
        ]
        w = sum(1 for r in recent if result_of(r) == "win")
        l = sum(1 for r in recent if result_of(r) == "loss")
        if w + l:
            print(f"直近{days}日: {len(recent)}試合 / {w}W {l}L / 勝率 {w/(w+l)*100:.1f}%")


def analyze_matchups(ranked: list[dict]) -> None:
    print("\n" + "=" * 60)
    print("2. 対戦キャラ別勝率（試合数10以上）")
    print("=" * 60)
    mu = defaultdict(lambda: [0, 0])
    for r in ranked:
        _, opp = sides_of(r)
        res = result_of(r)
        if res == "win":
            mu[opp.get("character_name")][0] += 1
        elif res == "loss":
            mu[opp.get("character_name")][1] += 1
    print(f"{'対戦キャラ':<12}{'試合':>4}{'勝':>4}{'敗':>4}{'勝率':>7}")
    for name, (w, l) in sorted(mu.items(), key=lambda x: -(x[1][0] + x[1][1])):
        if w + l >= 10:
            print(f"{name:<12}{w+l:>4}{w:>4}{l:>4}{w/(w+l)*100:>6.1f}%")


def analyze_lp_diff(ranked: list[dict]) -> None:
    print("\n" + "=" * 60)
    print("3. LP 差別勝率（相手LP - 自分LP）")
    print("=" * 60)
    buckets = defaultdict(lambda: [0, 0])
    for r in ranked:
        me, opp = sides_of(r)
        diff = opp.get("league_point", 0) - me.get("league_point", 0)
        if diff >= 2000:
            b = "格上(+2000〜)"
        elif diff >= 1000:
            b = "格上(+1000〜1999)"
        elif diff >= 300:
            b = "やや格上(+300〜999)"
        elif diff > -300:
            b = "同格(±300)"
        elif diff > -1000:
            b = "やや格下(-999〜-300)"
        else:
            b = "格下(-1000〜)"
        res = result_of(r)
        if res == "win":
            buckets[b][0] += 1
        elif res == "loss":
            buckets[b][1] += 1
    order = ["格上(+2000〜)", "格上(+1000〜1999)", "やや格上(+300〜999)", "同格(±300)", "やや格下(-999〜-300)", "格下(-1000〜)"]
    print(f"{'区分':<16}{'試合':>4}{'勝':>4}{'敗':>4}{'勝率':>7}")
    for b in order:
        w, l = buckets[b]
        if w + l:
            print(f"{b:<16}{w+l:>4}{w:>4}{l:>4}{w/(w+l)*100:>6.1f}%")


def analyze_rounds(ranked: list[dict]) -> None:
    print("\n" + "=" * 60)
    print("4. ラウンドスコア分析")
    print("=" * 60)
    first_round = [0, 0]
    r1win_match = [0, 0]
    r1loss_match = [0, 0]
    full_round = [0, 0, 0]
    finishers_w = Counter()
    finishers_l = Counter()

    for r in ranked:
        me, opp = sides_of(r)
        rr_me = me.get("round_results", [])
        rr_opp = opp.get("round_results", [])
        if not rr_me or not rr_opp or len(rr_me) != len(rr_opp):
            continue
        my_rounds = []
        for a, b in zip(rr_me, rr_opp):
            aw = a > 0 and a != 4
            bw = b > 0 and b != 4
            if aw and not bw:
                my_rounds.append("W")
            elif bw and not aw:
                my_rounds.append("L")
            else:
                my_rounds.append("D")
        wins = my_rounds.count("W")
        losses = my_rounds.count("L")
        if wins == losses:
            continue
        match_win = wins > losses

        if my_rounds[0] == "W":
            first_round[0] += 1
            r1win_match[0 if match_win else 1] += 1
        elif my_rounds[0] == "L":
            first_round[1] += 1
            r1loss_match[0 if match_win else 1] += 1

        if len(rr_me) == 3:
            full_round[0] += 1
            full_round[1 if match_win else 2] += 1

        for a, b in zip(rr_me, rr_opp):
            aw = a > 0 and a != 4
            bw = b > 0 and b != 4
            if aw != bw:
                val = a if aw else b
                if aw:
                    finishers_w[val] += 1
                else:
                    finishers_l[val] += 1

    total_first = sum(first_round)
    print(f"1R先取率: {first_round[0]}/{total_first} = {first_round[0]/total_first*100:.1f}%")
    print(f"1R先取した試合の勝率: {r1win_match[0]}/{sum(r1win_match)} = {r1win_match[0]/sum(r1win_match)*100:.1f}%")
    print(f"1R落とした試合の勝率: {r1loss_match[0]}/{sum(r1loss_match)} = {r1loss_match[0]/sum(r1loss_match)*100:.1f}%")
    print(f"フルラウンド率: {full_round[0]}/{len(ranked)} = {full_round[0]/len(ranked)*100:.1f}%")
    print(f"3R勝率: {full_round[1]}/{full_round[0]} = {full_round[1]/full_round[0]*100:.1f}%")
    print("\n決まり手（自分が取ったラウンド）: " + ", ".join(f"{FINISHER_NAMES.get(k, k)}:{v}" for k, v in sorted(finishers_w.items())))
    print("決まり手（自分が落としたラウンド）: " + ", ".join(f"{FINISHER_NAMES.get(k, k)}:{v}" for k, v in sorted(finishers_l.items())))


def analyze_hourly(ranked: list[dict]) -> None:
    print("\n" + "=" * 60)
    print("5. 時間帯別勝率（JST）")
    print("=" * 60)
    hourly = defaultdict(lambda: [0, 0])
    for r in ranked:
        h = datetime.fromtimestamp(int(r["uploaded_at"]), tz=JST).hour
        res = result_of(r)
        if res == "win":
            hourly[h][0] += 1
        elif res == "loss":
            hourly[h][1] += 1
    print(f"{'時間帯':<8}{'試合':>4}{'勝':>4}{'敗':>4}{'勝率':>7}")
    for h in range(24):
        w, l = hourly[h]
        if w + l:
            print(f"{h:02d}:00-{w+l:>4}{w:>4}{l:>4}{w/(w+l)*100:>6.1f}%")


def analyze_streaks(ranked: list[dict]) -> None:
    print("\n" + "=" * 60)
    print("6. 連勝/連敗パターンと連敗後の勝率（チルト検出）")
    print("=" * 60)
    seq = [result_of(r) for r in sorted(ranked, key=lambda x: int(x["uploaded_at"])) if result_of(r) != "draw"]
    w_streaks = Counter()
    l_streaks = Counter()
    cur = None
    streak = 0
    for res in seq:
        if res == cur:
            streak += 1
        else:
            if cur == "win":
                w_streaks[streak] += 1
            elif cur == "loss":
                l_streaks[streak] += 1
            cur = res
            streak = 1
    if cur == "win":
        w_streaks[streak] += 1
    elif cur == "loss":
        l_streaks[streak] += 1
    print(f"最大連勝: {max(w_streaks) if w_streaks else 0} / 最大連敗: {max(l_streaks) if l_streaks else 0}")
    print(f"連敗分布: {dict(sorted(l_streaks.items()))}")

    after_l = defaultdict(lambda: [0, 0])
    for i in range(len(seq)):
        k = 0
        j = i - 1
        while j >= 0 and seq[j] == "loss":
            k += 1
            j -= 1
        if k >= 1:
            after_l[min(k, 5)][0 if seq[i] == "win" else 1] += 1
    print(f"{'連敗数':<8}{'次戦勝':>6}{'次戦敗':>6}{'次戦勝率':>8}")
    for k in sorted(after_l):
        w, l = after_l[k]
        print(f"{k}連敗後{w:>6}{l:>6}{w/(w+l)*100:>7.1f}%")


def analyze_rematch(ranked: list[dict]) -> None:
    print("\n" + "=" * 60)
    print("7. 同一相手との連戦・再戦")
    print("=" * 60)
    sorted_r = sorted(ranked, key=lambda x: int(x["uploaded_at"]))
    after_first_win = [0, 0]
    after_first_loss = [0, 0]
    first_total = [0, 0]
    rematch_total = [0, 0]
    rematch_count = 0
    for i in range(len(sorted_r)):
        r = sorted_r[i]
        _, opp = sides_of(r)
        opp_id = opp.get("player", {}).get("short_id")
        prev_opp_id = sides_of(sorted_r[i - 1])[1].get("player", {}).get("short_id") if i > 0 else None
        is_first = prev_opp_id != opp_id
        res = result_of(r)
        if is_first:
            first_total[0 if res == "win" else 1] += 1
        else:
            rematch_count += 1
            rematch_total[0 if res == "win" else 1] += 1
            prev_res = result_of(sorted_r[i - 1])
            if prev_res == "win":
                after_first_win[0 if res == "win" else 1] += 1
            elif prev_res == "loss":
                after_first_loss[0 if res == "win" else 1] += 1
    print(f"連戦（直前と同一相手）の割合: {rematch_count}/{len(sorted_r)} = {rematch_count/len(sorted_r)*100:.1f}%")
    w, l = first_total
    print(f"初戦の勝率: {w/(w+l)*100:.1f}% ({w}W {l}L)")
    w, l = rematch_total
    print(f"再戦の勝率: {w/(w+l)*100:.1f}% ({w}W {l}L)")
    w, l = after_first_win
    print(f"初戦勝ち後の即再戦: {w/(w+l)*100:.1f}% ({w}W {l}L)")
    w, l = after_first_loss
    print(f"初戦負け後の即再戦: {w/(w+l)*100:.1f}% ({w}W {l}L)")


def analyze_sessions(ranked: list[dict]) -> None:
    print("\n" + "=" * 60)
    print("8. セッション分析（間隔15分以上でセッション区切り）")
    print("=" * 60)
    sorted_r = sorted(ranked, key=lambda x: int(x["uploaded_at"]))
    sessions = []
    cur_session = []
    prev_ts = None
    for r in sorted_r:
        ts = int(r["uploaded_at"])
        if prev_ts is not None and ts - prev_ts > 900:
            sessions.append(cur_session)
            cur_session = []
        cur_session.append(r)
        prev_ts = ts
    if cur_session:
        sessions.append(cur_session)

    pos = defaultdict(lambda: [0, 0])
    for s in sessions:
        for i, r in enumerate(s):
            key = i + 1 if i < 10 else 11
            pos[key][0 if result_of(r) == "win" else 1] += 1
    print(f"セッション数: {len(sessions)} / 平均 {len(ranked)/len(sessions):.1f}試合 / 最大 {max(len(s) for s in sessions)}試合")
    print(f"{'試合目':<8}{'勝':>4}{'敗':>4}{'勝率':>7}")
    for k in sorted(pos):
        w, l = pos[k]
        if w + l >= 20:
            label = str(k) if k <= 10 else "11+"
            print(f"{label:<8}{w:>4}{l:>4}{w/(w+l)*100:>6.1f}%")


def main() -> None:
    ranked = load_ranked()
    if not ranked:
        print(f"ランクマッチのデータが見つかりません: {DB_PATH}")
        return
    analyze_overall(ranked)
    analyze_matchups(ranked)
    analyze_lp_diff(ranked)
    analyze_rounds(ranked)
    analyze_hourly(ranked)
    analyze_streaks(ranked)
    analyze_rematch(ranked)
    analyze_sessions(ranked)


if __name__ == "__main__":
    main()
