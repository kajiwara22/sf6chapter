# ADR-080: GCP Functions（check-new-video）を廃止する

## ステータス

実装完了 - 2026-12-06

## 解く課題

- `docs/features.md`: [F11] 自動検知・重複防止
- `docs/intent.md`: P1（配信後に何もしなくてよい／運用の手間を増やさない）

## 文脈

### 現状

`packages/gcp-functions/check-new-video` は、Cloud Scheduler から 2 時間毎に呼び出され、
次の処理を行っていた（ADR-006 / ADR-007 / ADR-012）。

1. YouTube Data API（`forMine=True`）で自分の新着動画を取得
2. PS5 自動アップロード動画のタイトル自動書き換え（ADR-027）
3. Firestore の `processed_videos` に `status="queued"` を書き込む（キュー投入）

ローカル PC（`packages/local/`）は、ADR-036 で Pub/Sub を廃止して以降、
`status="queued"` のレコードをポーリング（`--mode once` / `--mode daemon`）して処理していた。

一方で、ADR-064 で `main.py --video-id <ID>` の単発実行が入り、
実際の運用は動画 ID を直接指定する経路が主になっている。自動検知パイプライン
（Scheduler → Function → Firestore キュー）は使われていない。

### 問題

- 未使用の Cloud Function・Cloud Scheduler・Pub/Sub トピック・Secret Manager・
  専用サービスアカウントが残り、課金・セキュリティ・棚卸しの管理コストになる
- コードベースにも `packages/gcp-functions/`、専用 CI ワークフロー、Dependabot 設定が残り、
  メンテナンス対象が増えている（Dependabot の PR もこのディレクトリに飛んでくる）
- 稼働しているように見えるため、動画処理の入口が 2 つあると誤解しやすい

### ユースケース

- 動画処理の入口を `--video-id` の 1 本に絞り、どこを直せばよいかを一目で分かるようにする
- GCP の課金・IAM・シークレットの棚卸し対象を、ローカルが実際に使うものだけに減らす

### 検討した選択肢

| 案 | 概要 | メリット | デメリット |
|---|---|---|---|
| A | `check-new-video` と関連 GCP リソースを削除する | コード・課金・IAM の管理対象が減る。入口が 1 本になる | PS5 タイトル書き換えと自動キュー投入が失われる |
| B | コードだけ削除し、GCP リソースは残す | 復旧は早い | 未使用リソースの課金・IAM が残り、問題が解決しない |
| C | 現状維持 | 変更なし | 使われないパイプラインの維持コストが続く |

## 決定

案 A を採用する。`packages/gcp-functions/` と関連する CI・Dependabot 設定を削除し、
GCP 側のリソースも削除する。

### 削除したもの（コード）

- `packages/gcp-functions/` ディレクトリ全体
- `.github/workflows/ci-check-new-video.yml`
- `.github/dependabot.yml` の `packages/gcp-functions/check-new-video` エントリ
- `packages/local/src/pubsub/` と `google-cloud-pubsub` 依存（ADR-036 以降の残骸）
- `README.md` / `CLAUDE.md` / `docs/architecture.drawio` の GCP ブロック記述

### 削除したもの（GCP リソース）

2026-12-06 に実測したうえで削除した。

| リソース | 識別子 | 実測 |
|---|---|---|
| Cloud Scheduler | `check-new-video-schedule`（asia-northeast1、`0 */2 * * *`、Asia/Tokyo） | 削除 |
| Cloud Functions（Gen2） | `check-new-video`（asia-northeast1、python312） | 削除（裏の Cloud Run サービスも消滅） |
| Pub/Sub トピック | `sf6-new-video` | 削除 |
| Pub/Sub サブスクリプション | `new-video-trigger` / `sf6-video-process-sub` | 元から存在せず（0 件） |
| Secret Manager | `youtube-client-id` / `youtube-client-secret` / `youtube-refresh-token` | 削除 |
| サービスアカウント | `check-new-video-sa` / `cloud-scheduler-invoker` | 削除 |

### 残したもの（継続利用）

| リソース | 理由 |
|---|---|
| Firestore の `processed_videos` コレクション | ローカルの `FirestoreClient` が重複防止・状態管理で利用 |
| OAuth クライアント（`client_secrets.json` の元） | ローカルの YouTube Data API / Vertex AI 認証で利用 |
| Vertex AI / YouTube Data API / Firestore API | ローカルが直接利用 |
| Firebase 用 SA・App Engine 既定 SA・Compute 既定 SA | Firestore / Firebase の動作に必要 |
| 他プロジェクトの Cloud Run（`sf6-data-dojo` / `prefecture-typing-game`） | 同一プロジェクトに同居。本 ADR の対象外 |
| Artifact Registry の `container-analysis-*` トピック | Artifact Registry が自動管理 |
| `cloudfunctions` / `run` / `cloudscheduler` / `pubsub` / `secretmanager` / `cloudbuild` API | 他の Cloud Run サービスが同居しているため無効化しない |

削除手順と検証方法は [docs/GCP_RESOURCE_DELETION.md](../GCP_RESOURCE_DELETION.md) に残す。

## 帰結

### トレードオフ

- 得るもの: 動画処理の入口が `--video-id` の 1 本になり、GCP 側の課金・IAM・シークレットの
  管理対象がローカルが実際に使うものだけになる
- 失うもの: 新着動画の自動検知・自動キュー投入。`--mode once` / `--mode daemon` は
  Firestore に `queued` レコードがある場合しか動かないため、新しい配信は手動で
  `--video-id` を指定する必要がある

### 影響

- 動画処理は `ENABLE_R2=true uv run python main.py --video-id <ID>` が唯一の入口になる
- Cloud Scheduler の定期実行が止まるため、GCP 側の課金は Firestore / Vertex AI / YouTube API の
  従量分のみになる
- シークレットが消えるため、`check-new-video` を復活させる場合は Secret Manager の再作成が必要
- `docs/architecture.drawio` の GCP ブロックは Firestore と API の説明だけに更新した

### 限界・未確定

- **PS5 自動アップロード動画のタイトル書き換え（ADR-027）は移設していない。**
  `check-new-video` 内にしか実装が無かったため、この機能は現時点で失われている。
  引き続き必要なら、ローカル PC または OBS タイトルアップデータ側への実装が別途必要
- `packages/local` の `--mode once` / `--mode daemon` は Firestore の `queued`
  レコードをポーリングする実装で、Pub/Sub のコードパスは既に通っていない
- Secret Manager のシークレットは 30 日間のソフト削除期間内なら復元できるが、
  復元手順は未検証
- 既存の `processed_videos` に `status="queued"` が残っている場合、そのレコードは
  従来どおりローカルが拾う。自動では積まれなくなる

### 関連 ADR

- [ADR-003: リポジトリ構成](003-repository-structure.md)
- [ADR-006: Firestore による重複防止](006-firestore-for-duplicate-prevention.md)
- [ADR-007: Cloud Scheduler 実行間隔最適化](007-cloud-scheduler-interval-optimization.md)
- [ADR-012: check-new-video Cloud Function 専用サービスアカウントの採用](012-check-new-video-dedicated-service-account.md)
- [ADR-027: PS5 自動アップロード動画のタイトル自動書き換え](027-ps5-auto-title-rename.md) - 移設が必要
- [ADR-036: Pub/Sub キューを Firestore キューに置き換える](036-replace-pubsub-with-firestore-queue.md)
- [ADR-064: 動画ID指定による本線フローの単発実行](064-single-scan-video-id-entrypoint.md) - 現在の主経路

## 変更履歴

- 2026-09-14: 初版（ADR-046 として作成）
- 2026-12-06: ADR-080 へ採番し直し、GCP リソース削除の実測結果と限界を追記
- 2026-12-06: `packages/local` の Pub/Sub 残骸（`src/pubsub/` と依存）を削除し、記述を更新
