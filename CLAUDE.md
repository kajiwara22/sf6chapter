# SF6 Chapter - プロジェクト概要

## このプロジェクトについて

SF6（ストリートファイター6）のYouTube配信動画から対戦シーンを自動検出し、YouTubeチャプターを生成するシステム。

## アーキテクチャ

**ローカルPC中心 + Cloudflare ハイブリッド構成**を採用。

```
[ローカルPC]
Pythonスクリプト
    → 動画IDを直接指定、または Firestore キューから取得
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

**注**: Cloudflare部分は現在Pages Functionsを使用していますが、将来的にWorkersへの移行可能性があります。詳細は[ADR-009](docs/adr/009-cloudflare-pages-to-workers-migration-strategy.md)を参照。

## 技術選定の理由

詳細は `docs/adr/` を参照。

- **Google Cloud**: YouTube Data API / Vertex AI (Gemini) / Firestore との親和性
- **Cloudflare Pages**: R2の無料エグレス、Accessの簡便な認証、Git連携CI/CD、自動プレビュー環境
- **Hono**: 軽量なWebフレームワーク、Pages/Workers両対応、TypeScript完全サポート
- **Parquet + DuckDB-WASM**: 高速検索、柔軟なSQLクエリ、R2非公開との両立
- **ローカルPC処理**: コスト$0、重い処理をクラウドに依存しない

## リポジトリ構成

```
sf6-chapter/
├── packages/
│   ├── local/                # ローカルPC用Python (uv)
│   └── web/                  # Cloudflare Pages + Functions
├── schema/                   # 共通JSONスキーマ
├── docs/
│   ├── adr/                  # アーキテクチャ決定記録
│   └── *.md                  # セットアップ手順等
└── CLAUDE.md                 # このファイル
```

## 現在のステータス

- [x] アーキテクチャ設計完了
- [x] ADR作成（001〜017）
- [x] スキーマ定義 (`schema/`)
- [x] ローカル処理実装 (`packages/local/`)
- [x] ローカル処理のDocker化（ADR-013）
- [x] GCP Functions実装 (`packages/gcp-functions/`) - ADR-080 で廃止
- [x] Firestore統合による重複防止
- [x] OAuth2認証実装（ローカル＋Cloud Functions） - Cloud Functions 側は ADR-080 で廃止
- [x] Cloud Scheduler 2時間間隔最適化 - ADR-080 で廃止
- [x] Webフロントエンド基本実装 (`packages/web/`)
- [x] Pages Functions APIエンドポイント実装（Presigned URL方式）
- [x] R2へのテストデータアップロード
- [x] ローカルでの統合テスト
- [x] Cloudflare Pagesデプロイ
- [x] Viteマニフェスト対応（ADR-016）
- [x] Cloudflare Access設定
- [x] 検出パラメータ最適化とパラメータ管理システム（ADR-017）
- [x] 中間ファイル形式の改善（ADR-018）
- [x] Geminiキャラクター認識精度の改善（ADR-019）
- [x] SF6 Battlelog対戦ログ収集システムの実装（ADR-020）
- [x] YouTubeチャプターとBattlelogリプレイのマッピング実装（ADR-021）
- [x] Battlelog API キャッシング機構（ADR-022）
- [x] Battlelog データ統合と Parquet Web 検索機能の実装（ADR-023）
- [x] Web UI 検索フィルター - Battlelog 勝敗結果対応（ADR-024）
- [x] Battlelog API 増分取得の最適化（ADR-025）
- [x] 対戦動画からの勝敗検出（RESULT 画面テンプレートマッチング）（ADR-026）
- [x] PS5 自動アップロード動画のタイトル自動書き換え（ADR-027） - 実装中
- [x] OBS ストリーミングイベント連動のYouTube動画タイトル更新（ADR-028） - 実装完了
- [x] chapters.json 手動修正のR2反映とParquetスキーマ簡素化（ADR-029）
- [x] Battlelogキャッシュデータを活用したマッチアップチャート機能（ADR-030）
- [x] Battlelog Parquet 変換・アップロードの main.py パイプライン統合（ADR-031）
- [x] Battlelog レポート生成ツール（AI分析連携用テキスト出力）（ADR-032）
- [x] Battlelog未マッチ時の画像前処理による再認識（ADR-033）
- [x] 対戦結果一覧ページの実装（SFBUFFライク + YouTubeリンク統合）（ADR-034）
- [x] レポートジェネレーターへの時間帯別勝率分析の追加（ADR-035）
- [x] Pub/Sub キューを Firestore キューに置き換える（ADR-036）
- [ ] Battlelog round_results 判定ロジックの修正（ADR-037）
- [x] Dependabot + GitHub Actions による依存関係自動更新の導入（ADR-038）
- [ ] GitHub Actions サードパーティ Action の SHA ピンニング（ADR-039）
- [x] packages/web のテスト戦略策定（ADR-040）
- [ ] 再認識後のBattlelogマッチング全体再実行（ADR-041）
- [x] Geminiキャラクター認識モデルの 2.5-flash-lite → 3.1-flash-lite (Vertex AI Flex PayGo, バッチ送信) への移行（ADR-042）
- [x] Dependabot エコシステムを `pip` から `uv` へ移行（ADR-043）
- [x] yt-dlp フラグメントエラー発生時のダウンロード中断（ADR-044）
- [x] DependabotのPyPIレジストリをTakumi Guard経由に変更（ADR-045）
- [x] LP推移グラフのWeb表示機能（ADR-046）
- [x] 対戦履歴へのラウンド単位結果表示（ADR-047）
- [x] ラウンド単位のドライブゲージ・SAゲージ時系列取得（ADR-048） - R2 反映済み（手元3本・`gauges` 47件 / `round_stats` 184行、Web 実データ描画確認のみ未実施）
- [x] ラウンド単位のカウンター・パニッシュカウンター回数取得（ADR-049） - 実装完了・手元3本のバックフィルと R2 反映済み
- [x] ラウンド単位の体力ゲージ時系列取得と3ゲージ統合表示（ADR-050） - R2 反映済み（手元3本、Web 実データ描画確認のみ未実施）
- [x] ゲージ詳細ページの独立化とラウンド集計項目の改善視点での再設計（ADR-051） - 実装・R2 反映済み（Web 実データ描画確認のみ未実施）
- [x] FINAL ROUND バナーの検出によるラウンド数不一致の解消（ADR-052） - 実装完了・手元 3 本を再処理して R2 反映済み（`DSgD_bQhxp0` 9 試合 / `JzKWGcwFt2w` / `Ndwu08Q--_M` もラウンド数修正）
- [x] SA ストックの一時的な下振れ（誤検出）除去による SA 使用回数の修正（ADR-053） - 実装完了・`DSgD_bQhxp0` を再処理して R2 反映済み（`saUsedCount` 154 → 44、`DSgD_bQhxp0_20` 1R は 2 → 0）
- [x] 回復可能ダメージ（白ゲージ）の観測と回復ゲート（ADR-054） - 実装完了・手元 3 本を再処理して R2 反映済み（Web 実データ描画確認のみ未実施）
- [x] OPFS によるクライアントキャッシュ（Parquet バイトと DuckDB データベース）（ADR-055） - 実装完了（Chrome 実機での効果測定・描画確認のみ未実施）
- [x] バーンアウト判定の白/グレー回復バー検出による高精度化（ADR-056） - 実装完了・f36vyEepil4 で検証（burnoutSec 平均 14.9→7.9秒）。20秒超18件の目視確認と他動画の横断確認は未実施
- [x] ラウンド終端のHUD途切れ検出によるdurationSecの正確化（ADR-057） - 実装完了・DSgD_bQhxp0/f36vyEepil4 で検証（99秒超0件）
- [x] 薄い黄色ゲージ（コンボダメージ表示）のピーク検出による maxComboDamage の追加（ADR-058） - 実装完了。真の白ゲージ（回復可能ダメージ）検出は将来課題
- [x] K.O.バナー検出による勝利演出中のhealth誤読の除去（ADR-059） - 実装完了（_38 R3 が 5.1%→94.0% に修正）。テンプレートの背景汎化は継続課題
- [x] ゲージ詳細ページのサイド表示切り替え（ADR-060） - 実装完了（Web 実データでの描画確認のみ未実施）
- [x] 低体力（25%以下）の黄色い体力ゲージの現在体力としての計測（ADR-061） - 実装完了・手元4本を再処理して R2 反映済み
- [x] A.K.I. の毒状態で紫になる体力ゲージの現在体力としての計測（ADR-062） - 実装完了・rNhYCktBpPM を再処理して R2 反映済み
- [x] K.O.文字の白/銀マスク照合による背景非依存のK.O.検出（ADR-063） - 実装完了・rNhYCktBpPM を再処理して R2 反映済み（koTimes 9→46件、ラウンド数不一致 0件）
- [x] 動画ID指定による本線フローの単発実行（1回走査）（ADR-064） - 実装完了・ovM5BMIsyKw で検証（従来の2回走査とゲージ本体データ一致）
- [x] バーンアウト判定の修正（低ドライブ警告の金色バーと白/銀回復バーの区別）（ADR-065） - 実装完了・3本で検証（`ovM5BMIsyKw` 70→18区間、`DSgD_bQhxp0` 148→33、`f36vyEepil4` 144→24。低ドライブ警告の誤検出と全画面白フラッシュの誤検出を解消）・R2 反映済み（`ovM5BMIsyKw`）
- [x] バーンアウト開始の「EMPTY」文字検出による確証（ADR-066） - 実装完了・`ovM5BMIsyKw`（16件・誤検出0）と `DSgD_bQhxp0`（31件）で検証
- [x] K.O. 誤検出の抑制とラウンド数整合による Battlelog マッピング補正（ADR-067） - 実装完了・`rf-kzjE9mTk` で検証（durationSec<10秒 30→0行、round_count mismatch 6→0件、YouTube チャプター 16章を Battlelog のキャラ名で補正）・`DSgD_bQhxp0` でも durationSec<10秒 8→0行を横断確認・R2 反映済み
- [x] パーフェクト勝利ラウンドの残体力・ラウンド長補正（ADR-068） - 実装完了・`NdfHMgNzGFU_4070` R3 の healthEnd 3.9→100%、パーフェクト勝利29ラウンド中28件を補正
- [x] 試合中のラウンド開始画面の誤検出による過分割チャプターの統合（ADR-069） - 実装完了・`F16OBc27nSc` で検証（検出 18→17、Battlelog 17/17、round_count mismatch 0、`1314` が 3 ラウンドに修正）
- [x] レポートジェネレーターへのラウンドスコア分析の追加（ADR-070） - 実装完了・ローカル 1,732試合で検証（1R取った試合 72.6% / 落とした試合 20.8%、フルラウンド率 45.3%、3R勝率 46.2%、決まり手の内訳を Markdown 出力）
- [x] Web へのラウンドスコア分析タブの追加（ADR-071） - 実装完了・DuckDB-WASM で CLI 版（ADR-070）と数値一致を検証（1,732試合・決まり手の内訳一致）。typecheck / test / build 通過
- [ ] バックラー公開統計の R2 統合と公開 MCP のローカル限定化（ADR-072） - collector（`packages/local/src/sf6_stats/`）・月次 workflow（`.github/workflows/monthly-sf6-stats.yml`）・report-generator `--external-stats` / `--video-id`・Web マッチアップタブの「バックラー平均」列まで実装済み。202508/202609 を R2 へアップロード済み。残りは sf6-stats-mcp-server の archive（別リポジトリ）と Web の実データ描画確認。D1 書き込みの無料枠警告の原因は実測 23,760行/月（dia API 202508）。併せて既存の `win_rate = val / 10` が誤り（実勝率は `_dsort`、`val` は相性スコア）であることを確認
- [x] Round 1 バナー検出漏れ試合の RESULT 画面・ROUND バナーからの復元（ADR-073） - 実装完了・`ukTrNgJY3Mw` で検証（10→11 試合、`round_stats` 54→58 行、Battlelog 11/11、mismatch 0、YouTube 11 章）・R2 反映済み
- [x] RESULT 画面から次試合 ROUND 1 バナーまでの許容間隔拡張と KO ガード（ADR-074） - 実装完了・`0SbYbTsTGSQ` で検証（16→17 試合、`round_stats` 84→88 行、チャプター 16→17 章、Battlelog 17/17 マッチ）・テスト追加
- [x] カウンター回数の表示をゲージ詳細ページへ集約（ADR-075） - 実装完了・対戦履歴のラウンド列は勝敗バッジのみ、詳細ページに「自分/相手の合計＋ラウンド別内訳」セクションを追加。typecheck / test (205件) / build 通過
- [x] ラウンド長（durationSec）の両サイド共通化（ADR-076） - 実装完了・`lHLbZGQ8z1E` で検証（側別の duration 不一致 21→0 ラウンド、最大差 36.1→0 秒、round_count mismatch 0）・R2 反映済み。回帰確認は `yLvxBJXxFRo`（不一致 7→0）。既存動画は再計測でバックフィルが必要
- [x] PERFECT 演出の拡大 K.O. 文字を検出する専用テンプレートの追加（ADR-077） - 実装完了・`lHLbZGQ8z1E` で koTimes 43→46（3 件のパーフェクトラウンドを検出）、3 秒間隔サンプリングで誤検出 0・R2 反映済み
- [x] キャラクター認識のバッチ分割と Battlelog 整合補正（ADR-078） - 実装完了・`WT__CPaqpxQ` で検証（13 枚一括の誤認識 5/13 → 4 枚分割で 0/13、round_count mismatch 1→0）・テスト 216 件通過
- [x] バーンアウト累計秒をラウンド長でクリップする（ADR-079） - 実装完了・`e6JD_J7lYjA` で検証（JP 合計 100.1→79.2 秒、各区間 2.9〜4.3 秒の過大を解消）・R2 反映済み
- [x] GCP Functions の廃止（`packages/gcp-functions/` 削除）（ADR-080） - 実装完了・GCP 側リソース（Scheduler / Function / Pub/Sub topic / Secret 3件 / SA 2件）も削除済み

## 次のタスク

### 高優先度
1. **本番環境での result フィールド反映確認**
   - `ENABLE_R2=true` でテスト実行し、R2 にアップロードされた Parquet の result が実際に反映されているか確認
   - DuckDB で検証

2. **既存動画データの修復**
   - `repair_result_from_intermediate.py` を使用して既存の処理済み動画を修復
   - 複数の動画でテストして信頼性確認

### 中優先度
3. **ADR-048〜052 の実運用**: R2 への反映は完了（手元3本）。残りは独立ページ `/matches/{matchId}`（試合サマリ・3ゲージ・ラウンド集計）の実データ描画確認
   - ADR-052 のラウンド検出修正で手元 3 本（`DSgD_bQhxp0` / `JzKWGcwFt2w` / `Ndwu08Q--_M`）を再処理済み。`Ndwu08Q--_M_962` は検出 1 ラウンド / Battlelog 2 ラウンドの不一致が残る
   - ADR-060 のサイド表示切り替え（両方 / 自分 / 相手）も Web 実データでの動作確認が未実施
4. **本番環境の動作確認**: デプロイ済みアプリケーションの総合テスト
5. **継続的な運用**: ローカルPC処理の安定稼働
6. **検出精度の継続的改善**: 他の動画での検証とパラメータの微調整

## 重要な設計判断

### 処理フロー

- **Firestore**: 処理済み動画の追跡、重複防止（キューとしても利用）

### データ構造

- JSONファイルを累積保存（生データ保全）
- Parquetファイルを都度更新（検索用）
- R2は完全非公開、Presigned URL経由でParquetをフロントエンドに配信
- Presigned URL有効期限: 1時間（詳細: [ADR-010](docs/adr/010-parquet-presigned-url.md)）

### 中間ファイル保存（人間確認用）

- **目的**: 自動検出・認識の誤検知を人間が確認・修正できるようにする
- **保存先**: `./intermediate/{video_id}/` （環境変数 `INTERMEDIATE_DIR` で変更可能）
- **保存内容**:
  - `detection_summary.json` - 検出サマリー（タイムスタンプ、信頼度など）
  - `frame_XXX_YYYs.png` - 検出フレーム画像（視覚的確認用）
  - `video_data.json` / `matches.json` / `chapters.json` - 最終結果データ
- **対象モード**: すべての実行モード（常駐/ワンショット/テスト）
- **手動修正**: `chapters.json`から誤検知の行を削除するだけで修正完了（「第N戦」は含まない形式）
- **詳細**: [ADR-011](docs/adr/011-intermediate-file-preservation.md), [ADR-018](docs/adr/018-intermediate-file-format-improvement.md)

### キャラクター名

- Gemini APIの認識結果にブレがあるため正規化テーブルを用意
- `config/character_aliases.json` で管理

### 検出パラメータ

- **設定ファイル**: `config/detection_params.json` で一元管理
- **プロファイル**: production/test/legacyの3つを用意
- **主要パラメータ**:
  - `threshold`: 検出の最小信頼度（デフォルト: 0.32）
  - `reject_threshold`: 除外判定の閾値（デフォルト: 0.30、Round 2/Final Round除外用）
  - `post_check_frames`: 後続フレームチェック数（デフォルト: 60、1秒分）
  - `post_check_reject_limit`: 除外判定の最大回数（デフォルト: 2）
- **切り替え方法**:
  - コマンドライン引数: `--detection-profile production`
  - 環境変数: `DETECTION_PROFILE=test`
- **パラメータログ**: 実行時に使用されたパラメータを自動的にログ出力
- **詳細**: [ADR-017](docs/adr/017-detection-parameter-optimization.md)

### 認証

#### Google Cloud API

- **すべてのAPI呼び出しでOAuth2認証を使用** (詳細: `docs/adr/004-oauth2-authentication-for-all-gcp-apis.md`)
- `oauth.py` の `get_oauth_credentials()` で統一的に認証情報を取得
- 環境変数 `GOOGLE_APPLICATION_CREDENTIALS` は使用しない
- 対象API: YouTube Data API, Cloud Firestore, Vertex AI (Gemini)
- トークンは `token.pickle` に保存（pickle形式、パスは引数で変更可能）
- クライアントシークレットは `client_secrets.json` から読み込み（パスは引数で変更可能）

#### Cloudflare R2

- **ローカルPC処理**: R2バケット専用APIトークンをSHA-256ハッシュ化してS3互換アクセス
- **Pages Functions**: R2 Bindingsで安全にアクセス
- Cloudflare Accessで自分のメールアドレスのみ許可
- R2への直接公開アクセスは不可

**詳細**: [ADR-005](docs/adr/005-r2-bucket-specific-api-token.md)

## 関連リソース

- 既存リポジトリ: https://github.com/kajiwara22/sf6chapter
- 構成図: `docs/architecture.drawio`

## 機能追加の前提

- 新機能は `docs/features.md` の課題ID（F1〜）を参照する。どの課題にも紐づかないなら、
  先に `docs/intent.md` を更新するか、作らない。
- 新しい ADR は `docs/adr/TEMPLATE.md` を使い、「解く課題」欄を必ず埋める（既存 ADR は変更しない）。
  ADR を追加したら、`README.md` の ADR 一覧にも1行追加する。
- 実装後は `docs/features.md` の該当行に「限界」を追記する（未検証・誤検出の残件を隠さない）。
- なぜこの機能が必要かの説明は `docs/intent.md` を参照し、README には機能の説明だけを書く。

## 開発時の注意

- **Python**: uvを使用 (`uv sync`, `uv run`)
- **Docker**: ローカル処理のDocker化対応（詳細: [ADR-013](docs/adr/013-local-package-dockerization.md)）
- **Node.js**: pnpm使用
- **Cloudflare**: wrangler CLI使用、Pages Functionsで実装
- **GCP**: gcloud CLI使用
- **環境変数**: miseを使用して管理（`.env`ファイルは使用しない）
- **設計方針**: Cloudflare Workersへの将来的な移行を想定し、Pages固有機能への依存を最小化（詳細: [ADR-009](docs/adr/009-cloudflare-pages-to-workers-migration-strategy.md)）

## カスタムスキル

### `/ml-tune` - パラメータチューニング支援

検出パラメータの調整を支援するスキル。Jupyter Notebookを使った分析ワークフローを標準化します。

**詳細**: [.claude/skills/ml-tune.md](.claude/skills/ml-tune.md)を参照

**既存のNotebook**: `packages/local/notebooks/` に以下が存在
- `detection_analysis.ipynb` - 検出結果の分析
- `false_positive_analysis.ipynb` - 偽陽性の分析
- `frame_quality_analysis.ipynb` - フレーム品質分析
- `parameter_optimization.ipynb` - パラメータ最適化
- `parameter_tuning.ipynb` - パラメータ調整
- `recognize_frame_offset_analysis.ipynb` - オフセット分析
- `reject_template_creator.ipynb` - 除外テンプレート作成
- `adr042_validation.ipynb` - ADR-042 バッチ送信vs個別送信の精度比較検証

**使い方**:
```
User: ml-tune スキルを使って、閾値分析用のNotebookを作成してください
```

### `/analyze-video` - 動画解析（チャプター生成・ゲージ計測・R2反映）

動画IDを指定して1本の配信を解析するスキル。本線フローの単発処理（1回走査）で、検出＋ゲージ（ADR-048）＋カウンター（ADR-049）→ 認識 → YouTubeチャプター更新 → R2アップロードまでを実行し、検証・報告まで行います。

**実体**: [.agents/skills/analyze-video/SKILL.md](.agents/skills/analyze-video/SKILL.md)（`.claude/skills/analyze-video` はシンボリックリンク）

**主なコマンド**:
```bash
cd packages/local
# 本番同様（Firestore に処理状態を記録）
ENABLE_R2=true uv run python main.py --video-id <VIDEO_ID>
# 再実行・検証用（Firestore を参照・更新しない）
ENABLE_R2=true uv run python main.py --video-id <VIDEO_ID> --no-firestore
```

**使い方**:
```
User: この動画を解析して https://youtube.com/live/<VIDEO_ID>
```

## OBS Title Updater

OBSストリーミングイベント連動でYouTube動画タイトルのプレースホルダー`{DateTime}`を自動置き換えするスクリプト。

### セットアップ

```bash
cd packages/obs-title-updater
uv sync
```

### 使用方法

**スタンドアロン実行**:
```bash
uv run python src/main.py
```

**OBSスクリプトからの呼び出し**:
```python
import subprocess

def on_event(event):
    if event == obs.OBS_FRONTEND_EVENT_STREAMING_STARTED:
        script_path = "/path/to/packages/obs-title-updater/src/main.py"
        subprocess.Popen(["/usr/bin/python3", script_path])
```

**詳細**: [packages/obs-title-updater/README.md](packages/obs-title-updater/README.md)を参照

## ローカル処理のデプロイ方法

`packages/local/`は開発PC・常駐PCのどちらでも動作可能です。

### 開発PC（uvを使用）

```bash
cd packages/local
uv sync
uv run python main.py --mode daemon
```

### 常駐PC（Dockerを使用、推奨）

```bash
cd packages/local
docker compose up -d
```

**詳細**: [DEPLOYMENT.md](packages/local/DEPLOYMENT.md)を参照

## ドキュメント管理

### ADR (Architecture Decision Records)

**管理場所**: `/docs/adr/`

重要なアーキテクチャ決定はすべて `/docs/adr/` に記録します。

**既存のADR**:
- [001: クラウドサービス選定](docs/adr/001-cloud-service-selection.md)
- [002: データ保存・検索基盤](docs/adr/002-data-storage-search.md)
- [003: リポジトリ構成](docs/adr/003-repository-structure.md)
- [004: OAuth2認証の統一](docs/adr/004-oauth2-authentication-for-all-gcp-apis.md)
- [005: R2バケット専用APIトークン](docs/adr/005-r2-bucket-specific-api-token.md)
- [006: Firestoreによる重複防止](docs/adr/006-firestore-for-duplicate-prevention.md)
- [007: Cloud Scheduler実行間隔最適化](docs/adr/007-cloud-scheduler-interval-optimization.md)
- [008: Cloud FunctionsでのOAuth2ユーザー認証](docs/adr/008-oauth2-user-authentication-in-cloud-functions.md)
- [009: Cloudflare PagesからWorkersへの段階的移行戦略](docs/adr/009-cloudflare-pages-to-workers-migration-strategy.md)
- [010: Parquetデータ取得方式（Presigned URL）](docs/adr/010-parquet-presigned-url.md)
- [011: 中間ファイル保存による人間確認フロー](docs/adr/011-intermediate-file-preservation.md)
- [012: check-new-video Cloud Function専用サービスアカウントの採用](docs/adr/012-check-new-video-dedicated-service-account.md)
- [013: ローカル処理パッケージのDocker化](docs/adr/013-local-package-dockerization.md)
- [014: Cloud FunctionのOIDC認証による保護](docs/adr/014-cloud-function-oidc-authentication.md)
- [015: Cloud Functionsでのgoogle-cloud-logging統合](docs/adr/015-google-cloud-logging-integration.md)
- [016: Viteマニフェストベースのアセット参照](docs/adr/016-vite-manifest-based-asset-reference.md)
- [017: 検出パラメータの最適化とパラメータ管理システムの導入](docs/adr/017-detection-parameter-optimization.md)
- [018: 中間ファイル形式の改善（手動修正の容易化）](docs/adr/018-intermediate-file-format-improvement.md)
- [019: Geminiキャラクター認識精度の改善](docs/adr/019-gemini-character-recognition-improvement.md)
- [020: SF6 Battlelog対戦ログ収集システムの実装](docs/adr/020-sf6-battlelog-collector-implementation.md)
- [021: YouTubeチャプターとBattlelogリプレイのマッピング実装](docs/adr/021-battlelog-chapter-mapping-implementation.md)
- [022: Battlelog API キャッシング機構（SQLite）](docs/adr/022-battlelog-api-caching-with-sqlite.md)
- [023: Battlelogデータ統合とParquet Web検索機能の実装](docs/adr/023-battlelog-data-integration-with-parquet-search.md)
- [024: Web UI 検索フィルター - Battlelog 勝敗結果対応](docs/adr/024-web-ui-search-filter-with-match-results.md)
- [025: Battlelog API 増分取得の最適化](docs/adr/025-battlelog-api-incremental-fetching-optimization.md)
- [026: 対戦動画からの勝敗検出（RESULT 画面テンプレートマッチング）](docs/adr/026-result-screen-match-outcome-detection.md)
- [027: PS5 自動アップロード動画のタイトル自動書き換え](docs/adr/027-ps5-auto-title-rename.md)
- [028: OBS ストリーミングイベント連動のYouTube動画タイトル更新](docs/adr/028-obs-streaming-event-driven-title-update.md)
- [029: chapters.json 手動修正のR2反映とParquetスキーマ簡素化](docs/adr/029-chapters-json-correction-and-parquet-schema-simplification.md)
- [030: Battlelogキャッシュデータを活用したマッチアップチャート機能](docs/adr/030-matchup-chart-from-battlelog-cache.md)
- [031: Battlelog Parquet 変換・アップロードの main.py パイプライン統合](docs/adr/031-battlelog-parquet-pipeline-integration.md)
- [036: Pub/Sub キューを Firestore キューに置き換える](docs/adr/036-replace-pubsub-with-firestore-queue.md)
- [037: Battlelog round_results の値の意味と match_result 判定ロジックの修正](docs/adr/037-battlelog-round-results-value-semantics.md)
- [038: Dependabot + GitHub Actions による依存関係自動更新の導入](docs/adr/038-dependabot-and-github-actions-for-dependency-updates.md)
- [039: GitHub Actions サードパーティ Action の SHA ピンニング](docs/adr/039-github-actions-sha-pinning.md)
- [040: packages/web のテスト戦略](docs/adr/040-web-package-testing-strategy.md)
- [041: 再認識後のBattlelogマッチング全体再実行](docs/adr/041-rematch-all-chapters-after-rerecognition.md)
- [042: Geminiキャラクター認識モデルの 2.5-flash-lite → 3.1-flash-lite (Vertex AI Flex PayGo, バッチ送信) への移行](docs/adr/042-gemini-model-migration-2.5-to-3.1-flash-lite.md)
- [043: Dependabot エコシステムを `pip` から `uv` へ移行](docs/adr/043-dependabot-pip-to-uv-ecosystem-migration.md)
- [044: yt-dlp フラグメントエラー発生時のダウンロード中断](docs/adr/044-yt-dlp-fragment-error-handling.md)
- [045: DependabotのPyPIレジストリをTakumi Guard経由に変更](docs/adr/045-dependabot-takumi-guard-pypi-registry.md)
- [046: LP推移グラフのWeb表示機能](docs/adr/046-lp-history-chart.md)
- [047: 対戦履歴へのラウンド単位結果表示（sfbuff 準拠）](docs/adr/047-match-history-round-results-display.md)
- [048: ラウンド単位のドライブゲージ・SAゲージ時系列取得](docs/adr/048-round-drive-sa-gauge-timeline-capture.md)
- [049: ラウンド単位のカウンター・パニッシュカウンター回数取得](docs/adr/049-round-counter-count-capture.md)
- [050: ラウンド単位の体力ゲージ時系列取得と3ゲージ統合表示](docs/adr/050-health-gauge-timeline-and-integrated-view.md)
- [051: ゲージ詳細ページの独立化とラウンド集計項目の改善視点での再設計](docs/adr/051-match-detail-page-and-round-stats-redesign.md)
- [052: FINAL ROUND バナーの検出によるラウンド数不一致の解消](docs/adr/052-final-round-banner-detection.md)
- [053: SA ストックの一時的な下振れ（誤検出）除去による SA 使用回数の修正](docs/adr/053-sa-stock-revert-suppression.md)
- [054: 回復可能ダメージ（白ゲージ）の観測と回復ゲート](docs/adr/054-health-recoverable-damage-observation.md)
- [055: OPFS によるクライアントキャッシュ（Parquet バイトと DuckDB データベース）](docs/adr/055-opfs-client-cache-for-parquet-and-duckdb.md)
- [056: バーンアウト判定の白/グレー回復バー検出による高精度化](docs/adr/056-burnout-detection-recover-bar.md)
- [057: ラウンド終端のHUD途切れ検出によるdurationSecの正確化](docs/adr/057-round-end-hud-gap-detection.md)
- [058: 薄い黄色ゲージ（コンボダメージ表示）のピーク検出による maxComboDamage の追加](docs/adr/058-combo-damage-yellow-gauge-peak.md)
- [059: K.O.バナー検出による勝利演出中のhealth誤読の除去](docs/adr/059-ko-banner-detection.md)
- [060: ゲージ詳細ページのサイド表示切り替え（片側のみ表示）](docs/adr/060-gauge-side-visibility-toggle.md)
- [061: 低体力（25%以下）の黄色い体力ゲージを現在体力として計測](docs/adr/061-low-health-yellow-gauge-as-current-health.md)
- [062: A.K.I. の毒状態で紫になる体力ゲージを現在体力として計測](docs/adr/062-poison-purple-health-gauge.md)
- [063: K.O.文字の白/銀マスク照合による背景非依存のK.O.検出](docs/adr/063-ko-banner-white-mask-detection.md)
- [064: 動画ID指定による本線フローの単発実行（1回走査）](docs/adr/064-single-scan-video-id-entrypoint.md)
- [065: バーンアウト判定の修正（低ドライブ警告の金色バーと白/銀回復バーの区別）](docs/adr/065-burnout-low-drive-warning-vs-recover-bar.md)
- [066: バーンアウト開始の「EMPTY」文字検出による確証](docs/adr/066-burnout-empty-banner-detection.md)
- [067: K.O. 誤検出の抑制とラウンド数整合による Battlelog マッピング補正](docs/adr/067-ko-misdetection-guard-and-round-count-matching.md)
- [068: パーフェクト勝利ラウンドの残体力・ラウンド長補正](docs/adr/068-perfect-round-health-and-duration-correction.md)
- [069: 試合中のラウンド開始画面の誤検出による過分割チャプターの統合](docs/adr/069-oversplit-chapter-merge-by-round-banner-count.md)
- [070: レポートジェネレーターへのラウンドスコア分析の追加](docs/adr/070-round-score-analysis-in-report-generator.md)
- [071: Web へのラウンドスコア分析タブの追加](docs/adr/071-web-round-score-tab.md)
- [072: バックラー公開統計の R2 統合と公開 MCP のローカル限定化](docs/adr/072-buckler-stats-r2-integration-and-mcp-local.md)
- [073: Round 1 バナー検出漏れ試合を RESULT 画面と ROUND バナーから復元する](docs/adr/073-recover-missing-match-from-result-screen.md)
- [074: RESULT 画面から次試合 ROUND 1 バナーまでの許容間隔を拡張する](docs/adr/074-result-to-next-banner-interval-extension.md)
- [075: カウンター回数の表示をゲージ詳細ページへ集約する](docs/adr/075-counter-display-on-match-detail-page.md)
- [076: ラウンド長（durationSec）の両サイド共通化](docs/adr/076-round-duration-shared-between-sides.md)
- [077: PERFECT 演出の拡大 K.O. 文字を検出する専用テンプレートの追加](docs/adr/077-perfect-ko-banner-template.md)
- [078: キャラクター認識のバッチ分割と Battlelog 整合補正](docs/adr/078-character-recognition-batch-split-and-reconcile.md)
- [079: バーンアウト累計秒をラウンド長でクリップする](docs/adr/079-burnout-sec-clip-to-round-duration.md)
- [080: GCP Functions（check-new-video）の廃止](docs/adr/080-remove-gcp-functions.md)

新しいアーキテクチャ決定を記録する際は、以下の 3 つのファイルを更新してください：
1. `docs/adr/XXX-title.md` - ADR ファイル作成
2. `docs/adr/README.md` - ADR 一覧に追加
3. `CLAUDE.md` - このファイルの ADR リスト + ステータスを更新

## BattlelogCollector のキャッシング機構

Battlelog API のレスポンスを SQLite でキャッシュし、重複リクエストを削減します。

### キャッシュキー

- `player_id` + `uploaded_at` の組み合わせで一意性を保証

### 使用方法

```python
from sf6_battlelog import BattlelogCollector, BattlelogCacheManager

# キャッシュマネージャーを初期化
cache = BattlelogCacheManager(db_path="./battlelog_cache.db")

# BattlelogCollector を初期化（キャッシュを統合）
collector = BattlelogCollector(
    build_id=build_id,
    auth_cookie=auth_cookie,
    cache=cache
)

# 対戦ログを取得（キャッシュ + API新規データのマージ）
replays = collector.get_replay_list_sync(player_id="1319673732", page=1)
```

### キャッシュ統計

```python
stats = cache.get_cache_stats()
print(f"総レコード数: {stats['total_records']}")
print(f"ユニークプレイヤー数: {stats['unique_players']}")
```

### キャッシュのクリア

```python
# 特定プレイヤーのキャッシュをクリア
cache.clear_cache(player_id="1319673732")

# 全キャッシュをクリア
cache.clear_cache()
```

詳細は [ADR-022](docs/adr/022-battlelog-api-caching-with-sqlite.md) を参照。

# セッション引き継ぎ

- セッション開始時にプロジェクトルートの `.claude/handovers/` ディレクトリを確認し、ファイルが存在すれば最新のものを読み込む
- セッション終了時や作業の区切りでは `/handover` の実行を促す
