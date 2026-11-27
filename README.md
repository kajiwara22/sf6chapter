# SF6 Chapter

SF6（ストリートファイター6）のYouTube配信動画から対戦シーンを自動検出し、YouTubeチャプターを生成するシステム。

## なぜ作ったか

自分の対戦は YouTube のアーカイブの中にしか残らず、「あのキャラにどう勝ったか／負けたか」を
見返すには動画を目視で探すしかありませんでした。キャラ別・対戦カード別に勝敗をすぐ探せて、
LP の推移とあわせて振り返れるようにする——それがこのシステムの目的です。

課題・成功の定義・やらないことは [docs/intent.md](docs/intent.md)、
機能と課題の対応は [docs/features.md](docs/features.md) にまとめています。

## 概要

YouTube配信動画から「ROUND 1」画面をテンプレートマッチングで検出し、Gemini APIでキャラクター名を認識、YouTubeの説明文にチャプターとして自動追加します。検出したデータはCloudflare R2に保存され、Webアプリケーションから検索可能です。

## アーキテクチャ

**Google Cloud + Cloudflare ハイブリッド構成**を採用。

```
[Google Cloud]
Cloud Scheduler (2時間毎)
    → Cloud Functions (新動画検知、OAuth2認証、Firestore重複防止)
    → Cloud Pub/Sub (メッセージキュー、7日間保持)

[ローカルPC]
Python常駐スクリプト
    → Pub/SubからPull
    → yt-dlpで動画ダウンロード
    → OpenCVでフレーム抽出・テンプレートマッチング
    → Gemini APIでキャラクター認識
    → YouTube Data APIでチャプター更新
    → Cloudflare R2へJSON/Parquetアップロード

[Cloudflare]
R2 (ストレージ、非公開)
    → Pages Functions (Hono) - APIエンドポイント
    → DuckDB-WASMでParquetをクエリ
    → Pages (静的サイト) - フロントエンド
    → Access (認証)
```

![アーキテクチャ図](docs/architecture.drawio.png)

## 主な機能

- **対戦シーン自動検出**: OpenCVテンプレートマッチングで「ROUND 1」画面を検出
  - 設定ファイル (`config/detection_params.json`) で検出パラメータをカスタマイズ可能
  - 偽陽性除外機能（Round 2/Final Roundの誤検出を防止）
- **キャラクター認識**: Gemini APIで対戦キャラクターを自動認識・正規化
- **YouTubeチャプター生成**: YouTube Data APIで動画説明文にチャプターを自動追加
- **対戦データ検索**: DuckDB-WASMによるクライアントサイドSQL検索
- **重複処理防止**: Firestoreで処理済み動画を追跡

## 技術スタック

### ローカル処理 (packages/local)

| 技術 | 用途 |
|------|------|
| Python 3.11+ | ランタイム |
| uv | パッケージ管理 |
| yt-dlp | 動画ダウンロード |
| OpenCV | テンプレートマッチング |
| Gemini API (Vertex AI) | キャラクター認識 |
| YouTube Data API | チャプター更新 |
| boto3 | R2アップロード (S3互換) |
| PyArrow | Parquet生成 |

### GCP Functions (packages/gcp-functions)

| 技術 | 用途 |
|------|------|
| Python 3.12 | ランタイム |
| Cloud Functions | 新動画検知 |
| Cloud Scheduler | 2時間毎の定期実行 |
| Cloud Pub/Sub | メッセージキュー |
| Firestore | 重複防止・状態管理 |

### Web (packages/web)

| 技術 | 用途 |
|------|------|
| Hono | Webフレームワーク |
| TypeScript | 型安全 |
| Vite | ビルドツール |
| DuckDB-WASM | クライアントサイドSQL |
| Cloudflare Pages | デプロイ |
| Cloudflare R2 | データストレージ |

## リポジトリ構成

```
sf6-chapter/
├── packages/
│   ├── local/                    # ローカルPC用Python処理
│   │   ├── src/
│   │   │   ├── pubsub/           # Pub/Sub受信
│   │   │   ├── firestore/        # 重複防止
│   │   │   ├── video/            # 動画ダウンロード
│   │   │   ├── detection/        # 対戦シーン検出
│   │   │   ├── character/        # キャラクター認識
│   │   │   ├── youtube/          # チャプター更新
│   │   │   └── storage/          # R2アップロード
│   │   ├── main.py               # エントリーポイント
│   │   ├── Dockerfile            # Docker化対応
│   │   └── pyproject.toml
│   │
│   ├── gcp-functions/
│   │   └── check-new-video/      # 新動画検知Cloud Function
│   │
│   └── web/                      # Cloudflare Pages + Functions
│       ├── src/
│       │   ├── server/           # Hono (APIルート)
│       │   ├── client/           # DuckDB-WASM検索
│       │   └── shared/           # 共通型定義
│       ├── wrangler.toml
│       └── package.json
│
├── schema/                       # 共通JSONスキーマ
│   ├── video.schema.json
│   ├── match.schema.json
│   └── character_aliases.schema.json
│
├── config/                       # 設定ファイル
│   ├── character_aliases.json    # キャラクター名正規化テーブル
│   └── detection_params.json     # 検出パラメータ設定
│
├── docs/
│   ├── adr/                      # アーキテクチャ決定記録
│   └── architecture.drawio       # 構成図
│
└── CLAUDE.md                     # プロジェクト詳細仕様
```

## セットアップ

### 前提条件

- Python 3.11+ (ローカル処理)
- Node.js 20+ / pnpm (Web)
- uv (Pythonパッケージ管理)
- Docker (オプション、常駐PC用)
- Google Cloud アカウント
- Cloudflare アカウント

### クイックスタート

#### 1. ローカル処理のセットアップ

```bash
cd packages/local
uv sync

# OAuth2認証（初回のみ、ブラウザが開く）
uv run python main.py --mode test --test-step download --video-id <VIDEO_ID>
```

詳細は [packages/local/README.md](packages/local/README.md) を参照。

#### 2. Webアプリケーションのセットアップ

```bash
cd packages/web
pnpm install
pnpm dev
```

詳細は [packages/web/README.md](packages/web/README.md) を参照。

### 環境変数

#### ローカル処理 (.env)

```bash
# Google Cloud
GOOGLE_CLOUD_PROJECT=your-project-id
PUBSUB_SUBSCRIPTION=projects/your-project-id/subscriptions/new-video-trigger

# Cloudflare R2
R2_ACCESS_KEY_ID=your-token-id
R2_SECRET_ACCESS_KEY=your-token-value-sha256-hash
R2_ENDPOINT_URL=your-account-id.r2.cloudflarestorage.com
R2_BUCKET_NAME=sf6-chapter-data
```

## 実行方法

### ローカル処理

```bash
cd packages/local

# 動画IDを指定した単発処理（1回走査・推奨）
# 検出＋ゲージ＋カウンターを1回の走査で計測し、YouTube更新・R2アップロードまで実行
ENABLE_R2=true uv run python main.py --video-id <VIDEO_ID>

# 再実行・検証用（Firestore を参照・更新しない）
ENABLE_R2=true uv run python main.py --video-id <VIDEO_ID> --no-firestore

# 常駐モード（Firestoreキューをポーリングして処理）
uv run python main.py --mode daemon

# ワンショットモード（Firestoreキューを1回取得）
uv run python main.py --mode once

# テストモード（個別処理）
uv run python main.py --mode test --test-step all --video-id <VIDEO_ID>
```

> `--mode test --test-step all` はテスト用の個別ステップ実行で、ゲージ・カウンターは計測されません（別途 `scripts/analyze_counters.py` などで計測が必要）。通常の動画処理には `--video-id` の単発処理を使ってください。詳細は [packages/local/README.md](packages/local/README.md) を参照。

### Docker（常駐PC推奨）

```bash
cd packages/local
docker compose up -d
```

詳細は [packages/local/DEPLOYMENT.md](packages/local/DEPLOYMENT.md) を参照。

### Webアプリケーション

```bash
cd packages/web

# 開発サーバー
pnpm dev

# ビルド & デプロイ
pnpm deploy
```

## ドキュメント

| ドキュメント | 内容 |
|---|---|
| [docs/intent.md](docs/intent.md) | なぜ作るか・誰のため・成功の定義・やらないこと |
| [docs/features.md](docs/features.md) | 機能と課題の対応（どの機能が何を解くか） |
| [docs/adr/](docs/adr/) | アーキテクチャ決定の履歴 |
| [CLAUDE.md](CLAUDE.md) | 開発手順・実装の詳細 |

### ADR (Architecture Decision Records)

重要なアーキテクチャ決定は `/docs/adr/` に記録しています。
新規 ADR は [TEMPLATE.md](docs/adr/TEMPLATE.md) を使用してください。

| ADR | タイトル |
|-----|---------|
| [001](docs/adr/001-cloud-service-selection.md) | クラウドサービス選定 |
| [002](docs/adr/002-data-storage-search.md) | データ保存・検索基盤 |
| [003](docs/adr/003-repository-structure.md) | リポジトリ構成 |
| [004](docs/adr/004-oauth2-authentication-for-all-gcp-apis.md) | OAuth2認証の統一 |
| [005](docs/adr/005-r2-bucket-specific-api-token.md) | R2バケット専用APIトークン |
| [006](docs/adr/006-firestore-for-duplicate-prevention.md) | Firestoreによる重複防止 |
| [007](docs/adr/007-cloud-scheduler-interval-optimization.md) | Cloud Scheduler実行間隔最適化 |
| [008](docs/adr/008-oauth2-user-authentication-in-cloud-functions.md) | Cloud FunctionsでのOAuth2ユーザー認証 |
| [009](docs/adr/009-cloudflare-pages-to-workers-migration-strategy.md) | Cloudflare PagesからWorkersへの段階的移行戦略 |
| [010](docs/adr/010-parquet-presigned-url.md) | Parquetデータ取得方式（Presigned URL） |
| [011](docs/adr/011-intermediate-file-preservation.md) | 中間ファイル保存による人間確認フロー |
| [012](docs/adr/012-check-new-video-dedicated-service-account.md) | check-new-video Cloud Function専用サービスアカウント |
| [013](docs/adr/013-local-package-dockerization.md) | ローカル処理パッケージのDocker化 |
| [014](docs/adr/014-cloud-function-oidc-authentication.md) | Cloud FunctionのOIDC認証による保護 |
| [015](docs/adr/015-google-cloud-logging-integration.md) | Cloud Functionsでのgoogle-cloud-logging統合 |
| [016](docs/adr/016-vite-manifest-based-asset-reference.md) | Viteマニフェストベースのアセット参照 |
| [017](docs/adr/017-detection-parameter-optimization.md) | 検出パラメータの最適化とパラメータ管理システムの導入 |
| [018](docs/adr/018-intermediate-file-format-improvement.md) | 中間ファイル形式の改善（手動修正の容易化） |
| [019](docs/adr/019-gemini-character-recognition-improvement.md) | Geminiキャラクター認識精度の改善 |
| [020](docs/adr/020-sf6-battlelog-collector-implementation.md) | SF6 Battlelog対戦ログ収集システムの実装 |
| [021](docs/adr/021-battlelog-chapter-mapping-implementation.md) | YouTubeチャプターとBattlelogリプレイのマッピング実装 |
| [022](docs/adr/022-battlelog-api-caching-with-sqlite.md) | Battlelog API キャッシング機構（SQLite） |
| [023](docs/adr/023-battlelog-data-integration-with-parquet-search.md) | Battlelogデータ統合とParquet Web検索機能の実装 |
| [024](docs/adr/024-web-ui-search-filter-with-match-results.md) | Web UI 検索フィルター - Battlelog 勝敗結果対応 |
| [025](docs/adr/025-battlelog-api-incremental-fetching-optimization.md) | Battlelog API 増分取得の最適化 |
| [026](docs/adr/026-result-screen-match-outcome-detection.md) | 対戦動画からの勝敗検出（RESULT 画面テンプレートマッチング） |
| [027](docs/adr/027-ps5-auto-title-rename.md) | PS5 自動アップロード動画のタイトル自動書き換え |
| [028](docs/adr/028-obs-streaming-event-driven-title-update.md) | OBS ストリーミングイベント連動のYouTube動画タイトル更新 |
| [029](docs/adr/029-chapters-json-correction-and-parquet-schema-simplification.md) | chapters.json 手動修正のR2反映とParquetスキーマ簡素化 |
| [030](docs/adr/030-matchup-chart-from-battlelog-cache.md) | Battlelogキャッシュデータを活用したマッチアップチャート機能 |
| [031](docs/adr/031-battlelog-parquet-pipeline-integration.md) | Battlelog Parquet 変換・アップロードの main.py パイプライン統合 |
| [032](docs/adr/032-battlelog-report-generator.md) | Battlelog レポート生成ツール（AI分析連携用テキスト出力） |
| [033](docs/adr/033-rerecognition-with-image-preprocessing.md) | Battlelog未マッチ時の画像前処理による再認識 |
| [034](docs/adr/034-match-history-page-with-youtube-links.md) | 対戦結果一覧ページの実装（SFBUFFライク + YouTubeリンク統合） |
| [035](docs/adr/035-hourly-win-rate-analysis-in-report-generator.md) | レポートジェネレーターへの時間帯別勝率分析の追加 |
| [036](docs/adr/036-replace-pubsub-with-firestore-queue.md) | Pub/Sub キューを Firestore キューに置き換える |
| [037](docs/adr/037-battlelog-round-results-value-semantics.md) | Battlelog round_results の値の意味と match_result 判定ロジックの修正 |
| [038](docs/adr/038-dependabot-and-github-actions-for-dependency-updates.md) | Dependabot + GitHub Actions による依存関係自動更新の導入 |
| [039](docs/adr/039-github-actions-sha-pinning.md) | GitHub Actions サードパーティ Action の SHA ピンニング |
| [040](docs/adr/040-web-package-testing-strategy.md) | packages/web のテスト戦略 |
| [041](docs/adr/041-rematch-all-chapters-after-rerecognition.md) | 再認識後のBattlelogマッチング全体再実行 |
| [042](docs/adr/042-gemini-model-migration-2.5-to-3.1-flash-lite.md) | Geminiキャラクター認識モデルの 2.5-flash-lite → 3.1-flash-lite (Vertex AI Flex PayGo, バッチ送信) への移行 |
| [043](docs/adr/043-dependabot-pip-to-uv-ecosystem-migration.md) | Dependabot エコシステムを `pip` から `uv` へ移行 |
| [044](docs/adr/044-yt-dlp-fragment-error-handling.md) | yt-dlp フラグメントエラー発生時のダウンロード中断 |
| [045](docs/adr/045-dependabot-takumi-guard-pypi-registry.md) | DependabotのPyPIレジストリをTakumi Guard経由に変更 |
| [046](docs/adr/046-lp-history-chart.md) | LP推移グラフのWeb表示機能 |
| [047](docs/adr/047-match-history-round-results-display.md) | 対戦履歴へのラウンド単位結果表示（sfbuff 準拠） |
| [048](docs/adr/048-round-drive-sa-gauge-timeline-capture.md) | ラウンド単位のドライブゲージ・SAゲージ時系列取得 |
| [049](docs/adr/049-round-counter-count-capture.md) | ラウンド単位のカウンター・パニッシュカウンター回数取得 |
| [050](docs/adr/050-health-gauge-timeline-and-integrated-view.md) | ラウンド単位の体力ゲージ時系列取得と3ゲージ統合表示 |
| [051](docs/adr/051-match-detail-page-and-round-stats-redesign.md) | ゲージ詳細ページの独立化とラウンド集計項目の改善視点での再設計 |
| [052](docs/adr/052-final-round-banner-detection.md) | FINAL ROUND バナーの検出によるラウンド数不一致の解消 |
| [053](docs/adr/053-sa-stock-revert-suppression.md) | SA ストックの一時的な下振れ（誤検出）除去による SA 使用回数の修正 |
| [054](docs/adr/054-health-recoverable-damage-observation.md) | 回復可能ダメージ（白ゲージ）の観測と回復ゲート |
| [055](docs/adr/055-opfs-client-cache-for-parquet-and-duckdb.md) | OPFS によるクライアントキャッシュ（Parquet バイトと DuckDB データベース） |
| [056](docs/adr/056-burnout-detection-recover-bar.md) | バーンアウト判定の白/グレー回復バー検出による高精度化 |
| [057](docs/adr/057-round-end-hud-gap-detection.md) | ラウンド終端のHUD途切れ検出によるdurationSecの正確化 |
| [058](docs/adr/058-combo-damage-yellow-gauge-peak.md) | 薄い黄色ゲージ（コンボダメージ表示）のピーク検出による maxComboDamage の追加 |
| [059](docs/adr/059-ko-banner-detection.md) | K.O.バナー検出による勝利演出中のhealth誤読の除去 |
| [060](docs/adr/060-gauge-side-visibility-toggle.md) | ゲージ詳細ページのサイド表示切り替え（片側のみ表示） |
| [061](docs/adr/061-low-health-yellow-gauge-as-current-health.md) | 低体力（25%以下）の黄色い体力ゲージを現在体力として計測 |
| [062](docs/adr/062-poison-purple-health-gauge.md) | A.K.I. の毒状態で紫になる体力ゲージを現在体力として計測 |
| [063](docs/adr/063-ko-banner-white-mask-detection.md) | K.O.文字の白/銀マスク照合による背景非依存のK.O.検出 |
| [064](docs/adr/064-single-scan-video-id-entrypoint.md) | 動画ID指定による本線フローの単発実行（1回走査） |
| [065](docs/adr/065-burnout-low-drive-warning-vs-recover-bar.md) | バーンアウト判定の修正（低ドライブ警告の金色バーと白/銀回復バーの区別） |
| [066](docs/adr/066-burnout-empty-banner-detection.md) | バーンアウト開始の「EMPTY」文字検出による確証 |
| [067](docs/adr/067-ko-misdetection-guard-and-round-count-matching.md) | K.O. 誤検出の抑制とラウンド数整合による Battlelog マッピング補正 |
| [068](docs/adr/068-perfect-round-health-and-duration-correction.md) | パーフェクト勝利ラウンドの残体力・ラウンド長補正 |
| [069](docs/adr/069-oversplit-chapter-merge-by-round-banner-count.md) | 試合中のラウンド開始画面の誤検出による過分割チャプターの統合 |
| [070](docs/adr/070-round-score-analysis-in-report-generator.md) | レポートジェネレーターへのラウンドスコア分析の追加 |
| [071](docs/adr/071-web-round-score-tab.md) | Web へのラウンドスコア分析タブの追加 |
| [072](docs/adr/072-buckler-stats-r2-integration-and-mcp-local.md) | バックラー公開統計の R2 統合と公開 MCP のローカル限定化 |
| [073](docs/adr/073-recover-missing-match-from-result-screen.md) | Round 1 バナー検出漏れ試合を RESULT 画面と ROUND バナーから復元する |
| [074](docs/adr/074-result-to-next-banner-interval-extension.md) | RESULT 画面から次試合 ROUND 1 バナーまでの許容間隔を拡張する |
| [075](docs/adr/075-counter-display-on-match-detail-page.md) | カウンター回数の表示をゲージ詳細ページへ集約する |
| [076](docs/adr/076-round-duration-shared-between-sides.md) | ラウンド長（durationSec）の両サイド共通化 |
| [077](docs/adr/077-perfect-ko-banner-template.md) | PERFECT 演出の拡大 K.O. 文字を検出する専用テンプレートの追加 |

## 認証方式

### Google Cloud API

すべてのAPI呼び出しでOAuth2認証を使用（詳細: [ADR-004](docs/adr/004-oauth2-authentication-for-all-gcp-apis.md)）

- YouTube Data API
- Vertex AI (Gemini API)
- Cloud Pub/Sub
- Cloud Firestore

### Cloudflare R2

- **ローカル処理**: R2バケット専用APIトークン（SHA-256ハッシュ化）
- **Pages Functions**: R2 Bindings
- **フロントエンド**: Presigned URL経由（有効期限1時間）
- **認証保護**: Cloudflare Access

詳細は [ADR-005](docs/adr/005-r2-bucket-specific-api-token.md)、[ADR-010](docs/adr/010-parquet-presigned-url.md) を参照。

## ライセンス

MIT
