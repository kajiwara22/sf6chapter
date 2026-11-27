# ADR-078: キャラクター認識のバッチ分割と Battlelog 整合補正

## ステータス

採用 - 2026-11-27（実装完了 2026-11-27）

## 文脈

### 問題: バッチ認識でフレームの対応が取り違えられ、以降の章がずれる

ADR-042 で Gemini へのキャラクター認識をバッチ送信（1 リクエストに複数フレーム）に
切り替えた。`WT__CPaqpxQ`（13 試合）を処理したところ、**5 章のキャラクターが実際の
フレームと異なる**結果になり、Battlelog とのマッチングも連鎖的に 1 つ後ろへずれた。

- チャプター: `585s JP VS LUKE` / `966s JP VS JP` / `1086s JP VS JURI` /
  `1206s C.VIPER VS JP` / `1344s JP VS RYU`
- 実際のフレーム: `585s KEN` / `966s LUKE` / `1086s JP` / `1206s JURI` / `1344s C.VIPER`
- 誤ったキャラはすべて **1 つ後の試合のキャラ** と一致していた

保存済みフレームを再認識して原因を切り分けた:

| 条件 | 誤り数 |
|---|---|
| 13 枚を 1 リクエストで送信 | **5 / 13** |
| 1 枚ずつ送信（該当 5 枚） | 0 / 5 |
| 4 枚ずつに分割 | **0 / 13** |
| 3 枚ずつに分割 | 1 / 13（偶発的な混同が残る） |

つまり保存フレーム自体は正しく、**1 リクエストに入れるフレーム数が多いと、モデルが
フレーム間の対応を取り違えて index に別フレームの結果を返す**のが原因である。
`recognize_from_frames` は index でレスポンスを対応付けているが、index が欠損しない限り
個別再認識にフォールバックしないため、この混同は検出できなかった。

### 検討したが採用しなかった案

Battlelog マッチングを「時刻順の 1:1 最適割当（ハンガリアン法など）」に変更する案は
採用しない。Battlelog には保存されない対戦があり、動画側の検出漏れ・過分割もあるため、
件数が一致することを前提とする割当は成立しない。

## 決定

### 1. バッチサイズを 4 に制限する

`CharacterRecognizer.recognize_from_frames` でフレームを `batch_size` ごとに分割して送信する。

- 既定値は 4。`CHARACTER_BATCH_SIZE` 環境変数で変更可能
- 実装は `_recognize_batch_chunk`（旧 `recognize_from_frames` の本体）をチャンクごとに呼ぶ
- 4 枚分割で 13 枚中 0 件の誤りを確認（3 枚では 1 件残ったため、小さければよいわけではない）

### 2. Battlelog 整合時にフレームを単独再認識する

Battlelog とマッチした章は正解のキャラが分かるので、認識結果と食い違った場合に
該当フレームだけを単独で再認識する（`SF6ChapterProcessor._reconcile_character_mismatch`）。

- 不一致を検出したら `logger.warning` で記録する
- フレームを単独送信で再認識し、**Battlelog のキャラと一致した場合のみ** 章タイトルと
  `matches.json` のキャラを更新する
- 一致しなければ認識値を保持し、警告のみ残す（Battlelog 側の誤りもあり得るため）

## 検証結果

`WT__CPaqpxQ` の保存済み 13 フレームで再現:

| 指標 | 修正前 | 修正後 |
|---|---|---|
| 13 枚一括の誤認識 | 5 / 13 | — |
| 4 枚分割の誤認識 | — | **0 / 13** |
| ユニットテスト | — | 216 件通過（本 ADR で 7 件追加） |
| `round_count` mismatch | 1 件（`_1206`） | **0 件** |

## 実装状況（2026-11-27）

| ファイル | 内容 |
|---|---|
| `packages/local/src/character/recognizer.py` | `batch_size` の追加、`recognize_from_frames` のチャンク分割、`_recognize_batch_chunk` への切り出し |
| `packages/local/main.py` | `_reconcile_character_mismatch` の追加と `process_video` からの呼び出し |
| `packages/local/tests/test_character_reconcile.py` | 分割送信 3 件、整合補正 4 件のテスト |

## 残課題

- `WT__CPaqpxQ` の既存データは、修正スクリプトで Battlelog のアップロード時刻順に
  1:1 対応させて補正した（`scripts/fix_wt__cpaqpxq_mapping.py`）。今後は本 ADR の
  分割送信により同じずれは発生しない想定
- バッチサイズ 4 でも稀に混同が起こり得るため、整合補正（決定 2）と併用する

## 関連ADR

- [ADR-042: Geminiキャラクター認識モデルの移行](042-gemini-model-migration-2.5-to-3.1-flash-lite.md) - バッチ送信の導入
- [ADR-033: Battlelog未マッチ時の画像前処理による再認識](033-battlelog-unmatched-frame-rerecognition.md) - 未マッチ章の再認識
- [ADR-067: K.O. 誤検出の抑制とラウンド数整合による Battlelog マッピング補正](067-ko-misdetection-guard-and-round-count-matching.md) - ラウンド数による救済候補
- [ADR-041: 再認識後のBattlelogマッチング全体再実行](041-rematch-all-chapters-after-rerecognition.md) - 再認識後の再マッチング
