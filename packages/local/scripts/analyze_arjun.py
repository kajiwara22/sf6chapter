#!/usr/bin/env python3
"""
アルジュン戦専用の勝率分析スクリプト（対策の効果測定用）

アルジュン対策の練習前後で勝率・1R先取率・ストレート負け率の変化を計測する。

Usage:
    cd packages/local
    .venv/bin/python scripts/analyze_arjun.py [--since YYYY-MM-DD]

    --since を指定すると、その日付以降の試合のみ集計（対策開始後の効果測定に使う）
"""

import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

JST = timezone(timedelta(hours=9))
DB_PATH = Path(__file__).parent.parent / "battlelog_cache.db"
ME = 1319673732
FINISHER_NAMES = {1: "通常KO", 2: "ChipKO", 3: "TimeUp", 5: "OD", 6: "SA", 7: "CA", 8: "Perfect"}


def load_ranked(since: str | None) -> list[dict]:
    conn = sqlite3.connect(DB_PATH)
    rows = [json.loads(r[0]) for r in conn.execute("SELECT replay_data FROM replay_cache")]
    ranked = [r for r in rows if r["replay_battle_type"] == 1]
    if since:
        cutoff = datetime.strptime(since, "%Y-%m-%d").replace(tzinfo=JST)
        ranked = [r for r in ranked if datetime.fromtimestamp(int(r["uploaded_at"]), tz=JST) >= cutoff]
    return ranked


def result_of(replay: dict) -> str:
    p1 = replay["player1_info"]
    p2 = replay["player2_info"]
    w1 = sum(1 for v in p1.get("round_results", []) if v > 0 and v != 4)
    w2 = sum(1 for v in p2.get("round_results", []) if v > 0 and v != 4)
    me_is_p1 = p1.get("player", {}).get("short_id") == ME
    if me_is_p1:
        return "win" if w1 > w2 else ("draw" if w1 == w2 else "loss")
    return "win" if w2 > w1 else ("draw" if w1 == w2 else "loss")


def sides_of(replay: dict) -> tuple[dict, dict]:
    p1 = replay["player1_info"]
    p2 = replay["player2_info"]
    if p1.get("player", {}).get("short_id") == ME:
        return p1, p2
    return p2, p1


def analyze(arjun: list[dict], label: str) -> None:
    print("=" * 60)
    print(f"アルジュン戦分析: {label}")
    print("=" * 60)
    if not arjun:
        print("アルジュン戦のデータがありません")
        return

    w = sum(1 for r in arjun if result_of(r) == "win")
    l = sum(1 for r in arjun if result_of(r) == "loss")
    print(f"試合数: {len(arjun)} / {w}W {l}L / 勝率 {w/(w+l)*100:.1f}%")

    first_round = [0, 0]
    r1win_match = [0, 0]
    r1loss_match = [0, 0]
    full = [0, 0, 0]
    fin_l = Counter()
    straight_loss = 0
    straight_win = 0
    perfect_loss = 0

    for r in arjun:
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
            full[0] += 1
            full[1 if match_win else 2] += 1
        elif len(rr_me) == 2:
            if match_win:
                straight_win += 1
            else:
                straight_loss += 1

        for a, b in zip(rr_me, rr_opp):
            aw = a > 0 and a != 4
            bw = b > 0 and b != 4
            if bw and not aw:
                fin_l[b] += 1
                if b == 8:
                    perfect_loss += 1

    print(f"1R先取率: {first_round[0]}/{sum(first_round)} = {first_round[0]/sum(first_round)*100:.1f}%")
    print(f"1R先取時の勝率: {r1win_match[0]}/{sum(r1win_match)} = {r1win_match[0]/sum(r1win_match)*100:.1f}%")
    print(f"1R被先取時の勝率: {r1loss_match[0]}/{sum(r1loss_match)} = {r1loss_match[0]/sum(r1loss_match)*100:.1f}%")
    print(f"ストレート勝ち: {straight_win} / ストレート負け: {straight_loss}")
    print(f"フルラウンド率: {full[0]}/{len(arjun)} = {full[0]/len(arjun)*100:.1f}% / 3R勝率: {full[1]}/{full[0]} = {full[1]/full[0]*100:.1f}%")
    print(f"被パーフェクト: {perfect_loss} ラウンド")
    print("負けラウンドの決まり手: " + ", ".join(f"{FINISHER_NAMES.get(k, k)}:{v}" for k, v in sorted(fin_l.items())))

    # LP差別
    buckets = defaultdict(lambda: [0, 0])
    for r in arjun:
        me, opp = sides_of(r)
        diff = opp.get("league_point", 0) - me.get("league_point", 0)
        if diff >= 500:
            b = "格上(+500〜)"
        elif diff >= 0:
            b = "微格上(0〜499)"
        elif diff >= -500:
            b = "微格下(-499〜0)"
        else:
            b = "格下(-500〜)"
        res = result_of(r)
        if res == "win":
            buckets[b][0] += 1
        elif res == "loss":
            buckets[b][1] += 1
    print("LP差別: " + " / ".join(
        f"{b} {ww}W {ll}L ({ww/(ww+ll)*100:.0f}%)" for b, (ww, ll) in buckets.items() if ww + ll
    ))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--since", help="この日付以降のみ集計 (YYYY-MM-DD)")
    args = parser.parse_args()

    ranked = load_ranked(args.since)
    arjun = [r for r in ranked if sides_of(r)[1].get("character_name") == "アルジュン"]
    label = f"{args.since}〜" if args.since else "全期間"
    analyze(arjun, label)


if __name__ == "__main__":
    main()
