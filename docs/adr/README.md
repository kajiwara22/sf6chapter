# Architecture Decision Records (ADR)

本ディレクトリには、SF6 Chapter自動生成システムのアーキテクチャ決定記録を格納しています。

## ADR一覧

| ID | タイトル | ステータス | 決定日 |
|----|---------|----------|--------|
| [001](./001-cloud-service-selection.md) | クラウドサービス選定 | 採用 | 2024-12-28 |
| [002](./002-data-storage-search.md) | データストレージ・検索方式 | 採用 | 2024-12-28 |
| [003](./003-repository-structure.md) | リポジトリ構成 | 採用 | 2024-12-28 |
| [004](./004-oauth2-authentication-for-all-gcp-apis.md) | ローカルPC処理でOAuth2認証を使用 | 採用 | 2025-12-31 |
| [005](./005-r2-bucket-specific-api-token.md) | R2バケット専用APIトークンとSHA-256認証 | 採用 | 2026-01-01 |
| [006](./006-firestore-for-duplicate-prevention.md) | Firestoreによる処理済み動画の追跡 | 採用 | 2025-12-31 |
| [007](./007-cloud-scheduler-interval-optimization.md) | Cloud Schedulerの実行間隔最適化 | 採用 | 2026-01-02 |
| [008](./008-oauth2-user-authentication-in-cloud-functions.md) | Cloud FunctionsでのOAuth2ユーザー認証実装 | 採用 | 2026-01-02 |
| [009](./009-cloudflare-pages-to-workers-migration-strategy.md) | Cloudflare PagesからWorkersへの段階的移行戦略 | 採用 | 2026-01-04 |
| [010](./010-parquet-presigned-url.md) | Parquetデータ取得方式 - Presigned URL | 採用 | 2026-01-03 |
| [011](./011-intermediate-file-preservation.md) | 中間ファイル保存による人間確認フロー | 採用 | 2026-01-03 |
| [012](./012-check-new-video-dedicated-service-account.md) | check-new-video Cloud Function専用サービスアカウントの採用 | 採用 | 2026-01-04 |
| [013](./013-local-package-dockerization.md) | ローカル処理パッケージのDocker化 | 採用 | 2026-01-09 |
| [014](./014-cloud-function-oidc-authentication.md) | Cloud FunctionのOIDC認証による保護 | 採用 | 2026-01-09 |
| [015](./015-google-cloud-logging-integration.md) | Cloud Functionsでのgoogle-cloud-logging統合 | 採用 | 2026-01-09 |
| [016](./016-vite-manifest-based-asset-reference.md) | Viteマニフェストベースのアセット参照 | 採用 | 2026-01-10 |
| [017](./017-detection-parameter-optimization.md) | 検出パラメータの最適化とパラメータ管理システムの導入 | 採用 | 2026-01-12 |
| [018](./018-intermediate-file-format-improvement.md) | 中間ファイル形式の改善（手動修正の容易化） | 採用 | 2026-01-12 |
| [019](./019-gemini-character-recognition-improvement.md) | Geminiキャラクター認識精度の改善 | 採用 | 2026-02-04 |
| [020](./020-sf6-battlelog-collector-implementation.md) | SF6 Battlelog 対戦ログ収集システムの実装 | 採用 | 2026-02-17 |
| [021](./021-battlelog-chapter-mapping-implementation.md) | YouTube チャプターと Battlelog リプレイのマッピング実装 | 採用 | 2026-02-17 |
| [022](./022-battlelog-api-caching-with-sqlite.md) | Battlelog API キャッシング機構（SQLite） | 採用 | 2026-02-17 |
| [023](./023-battlelog-data-integration-with-parquet-search.md) | Battlelog データ統合と Parquet Web 検索機能の実装 | 採用 | 2026-02-17 |
| [024](./024-web-ui-search-filter-with-match-results.md) | Web UI 検索フィルター - Battlelog 勝敗結果対応 | 提案 | 2026-02-17 |
| [025](./025-battlelog-api-incremental-fetching-optimization.md) | Battlelog API 増分取得の最適化 | 採用 | 2026-02-17 |
| [026](./026-result-screen-match-outcome-detection.md) | 対戦動画からの勝敗検出（RESULT 画面テンプレートマッチング） | 提案 | 2026-02-19 |
| [027](./027-ps5-auto-title-rename.md) | PS5 自動アップロード動画のタイトル自動書き換え | 提案 | 2026-02-24 |
| [028](./028-obs-streaming-event-driven-title-update.md) | OBS ストリーミングイベント連動のYouTube動画タイトル更新 | 採用 | 2026-02-25 |
| [029](./029-chapters-json-correction-and-parquet-schema-simplification.md) | chapters.json 手動修正のR2反映とParquetスキーマ簡素化 | 提案 | 2026-03-04 |
| [030](./030-matchup-chart-from-battlelog-cache.md) | Battlelogキャッシュデータを活用したマッチアップチャート機能 | 提案 | 2026-03-08 |
| [031](./031-battlelog-parquet-pipeline-integration.md) | Battlelog Parquet 変換・アップロードの main.py パイプライン統合 | 提案 | 2026-03-08 |
| [032](./032-battlelog-report-generator.md) | Battlelog レポート生成ツール（AI分析連携用テキスト出力） | 採用 | 2026-03-18 |
| [033](./033-rerecognition-with-image-preprocessing.md) | Battlelog未マッチ時の画像前処理による再認識 | 採用 | 2026-03-20 |
| [034](./034-match-history-page-with-youtube-links.md) | 対戦結果一覧ページの実装（SFBUFFライク + YouTubeリンク統合） | 提案 | 2026-04-09 |
| [035](./035-hourly-win-rate-analysis-in-report-generator.md) | レポートジェネレーターへの時間帯別勝率分析の追加 | 採用 | 2026-04-21 |
| [036](./036-replace-pubsub-with-firestore-queue.md) | Pub/Sub キューを Firestore キューに置き換える | 提案 | 2026-04-27 |
| [037](./037-battlelog-round-results-value-semantics.md) | Battlelog round_results の値の意味と match_result 判定ロジックの修正 | 提案 | 2026-05-02 |
| [038](./038-dependabot-and-github-actions-for-dependency-updates.md) | Dependabot + GitHub Actions による依存関係自動更新の導入 | 採用 | 2026-05-05 |
| [039](./039-github-actions-sha-pinning.md) | GitHub Actions サードパーティ Action の SHA ピンニング | 採用 | 2026-05-05 |
| [040](./040-web-package-testing-strategy.md) | packages/web のテスト戦略 | 採用 | 2026-05-05 |
| [041](./041-rematch-all-chapters-after-rerecognition.md) | 再認識後のBattlelogマッチング全体再実行 | 提案 | 2026-05-07 |
| [042](./042-gemini-model-migration-2.5-to-3.1-flash-lite.md) | Geminiキャラクター認識モデルの 2.5-flash-lite → 3.1-flash-lite (Vertex AI Flex PayGo, バッチ送信) への移行 | 採用（2026-05-24 訂正） | 2026-05-20 |
| [043](./043-dependabot-pip-to-uv-ecosystem-migration.md) | Dependabot エコシステムを `pip` から `uv` へ移行 | 採用 | 2026-05-21 |
| [044](./044-yt-dlp-fragment-error-handling.md) | yt-dlp フラグメントエラー発生時のダウンロード中断 | 採用 | 2026-06-08 |
| [045](./045-dependabot-takumi-guard-pypi-registry.md) | DependabotのPyPIレジストリをTakumi Guard経由に変更 | 採用 | 2026-06-11 |
| [046](./046-lp-history-chart.md) | LP推移グラフのWeb表示機能 | 採用 | 2026-10-03 |
| [047](./047-match-history-round-results-display.md) | 対戦履歴へのラウンド単位結果表示（sfbuff 準拠） | 採用 | 2026-10-06 |
| [048](./048-round-drive-sa-gauge-timeline-capture.md) | ラウンド単位のドライブゲージ・SAゲージ時系列取得 | 採用 | 2026-10-10 |
| [049](./049-round-counter-count-capture.md) | ラウンド単位のカウンター・パニッシュカウンター回数取得 | 採用 | 2026-10-10 |
| [050](./050-health-gauge-timeline-and-integrated-view.md) | ラウンド単位の体力ゲージ時系列取得と3ゲージ統合表示 | 採用 | 2026-10-10 |
| [051](./051-match-detail-page-and-round-stats-redesign.md) | ゲージ詳細ページの独立化とラウンド集計項目の改善視点での再設計 | 採用 | 2026-10-10 |
| [052](./052-final-round-banner-detection.md) | FINAL ROUND バナーの検出によるラウンド数不一致の解消 | 採用 | 2026-10-10 |
| [053](./053-sa-stock-revert-suppression.md) | SA ストックの一時的な下振れ（誤検出）除去による SA 使用回数の修正 | 採用 | 2026-10-11 |
| [054](./054-health-recoverable-damage-observation.md) | 回復可能ダメージ（白ゲージ）の観測と回復ゲート | 採用 | 2026-10-11 |
| [055](./055-opfs-client-cache-for-parquet-and-duckdb.md) | OPFS によるクライアントキャッシュ（Parquet バイトと DuckDB データベース） | 採用 | 2026-10-11 |
| [056](./056-burnout-detection-recover-bar.md) | バーンアウト判定の白/グレー回復バー検出による高精度化 | 採用 | 2026-10-12 |
| [057](./057-round-end-hud-gap-detection.md) | ラウンド終端のHUD途切れ検出によるdurationSecの正確化 | 採用 | 2026-10-12 |
| [058](./058-combo-damage-yellow-gauge-peak.md) | 薄い黄色ゲージ（コンボダメージ表示）のピーク検出による maxComboDamage の追加 | 採用 | 2026-10-12 |
| [059](./059-ko-banner-detection.md) | K.O.バナー検出による勝利演出中のhealth誤読の除去 | 採用 | 2026-10-12 |
| [060](./060-gauge-side-visibility-toggle.md) | ゲージ詳細ページのサイド表示切り替え（片側のみ表示） | 採用 | 2026-10-12 |
| [061](./061-low-health-yellow-gauge-as-current-health.md) | 低体力（25%以下）の黄色い体力ゲージを現在体力として計測 | 採用 | 2026-10-13 |
| [062](./062-poison-purple-health-gauge.md) | A.K.I. の毒状態で紫になる体力ゲージを現在体力として計測 | 採用 | 2026-10-13 |
| [063](./063-ko-banner-white-mask-detection.md) | K.O.文字の白/銀マスク照合による背景非依存のK.O.検出 | 採用 | 2026-10-13 |
| [064](./064-single-scan-video-id-entrypoint.md) | 動画ID指定による本線フローの単発実行（1回走査） | 採用 | 2026-10-14 |
| [065](./065-burnout-low-drive-warning-vs-recover-bar.md) | バーンアウト判定の修正（低ドライブ警告の金色バーと白/銀回復バーの区別） | 採用 | 2026-10-14 |
| [066](./066-burnout-empty-banner-detection.md) | バーンアウト開始の「EMPTY」文字検出による確証 | 採用 | 2026-10-14 |
| [067](./067-ko-misdetection-guard-and-round-count-matching.md) | K.O. 誤検出の抑制とラウンド数整合による Battlelog マッピング補正 | 採用 | 2026-10-17 |
| [068](./068-perfect-round-health-and-duration-correction.md) | パーフェクト勝利ラウンドの残体力・ラウンド長補正 | 採用 | 2026-10-28 |
| [069](./069-oversplit-chapter-merge-by-round-banner-count.md) | 試合中のラウンド開始画面の誤検出による過分割チャプターの統合 | 採用 | 2026-10-29 |
| [070](./070-round-score-analysis-in-report-generator.md) | レポートジェネレーターへのラウンドスコア分析の追加 | 採用 | 2026-10-31 |
| [071](./071-web-round-score-tab.md) | Web へのラウンドスコア分析タブの追加 | 採用 | 2026-10-31 |
| [072](./072-buckler-stats-r2-integration-and-mcp-local.md) | バックラー公開統計の R2 統合と公開 MCP のローカル限定化 | 採用 | 2026-11-02 |
| [073](./073-recover-missing-match-from-result-screen.md) | Round 1 バナー検出漏れ試合を RESULT 画面と ROUND バナーから復元する | 採用 | 2026-11-03 |
| [074](./074-result-to-next-banner-interval-extension.md) | RESULT 画面から次試合 ROUND 1 バナーまでの許容間隔を拡張する | 採用 | 2026-11-04 |
| [075](./075-counter-display-on-match-detail-page.md) | カウンター回数の表示をゲージ詳細ページへ集約する | 採用 | 2026-11-04 |
| [076](./076-round-duration-shared-between-sides.md) | ラウンド長（durationSec）の両サイド共通化 | 採用 | 2026-11-08 |
| [077](./077-perfect-ko-banner-template.md) | PERFECT 演出の拡大 K.O. 文字を検出する専用テンプレートの追加 | 採用 | 2026-11-08 |
| [078](./078-character-recognition-batch-split-and-reconcile.md) | キャラクター認識のバッチ分割と Battlelog 整合補正 | 採用 | 2026-11-27 |
| [079](./079-burnout-sec-clip-to-round-duration.md) | バーンアウト累計秒をラウンド長でクリップする | 採用 | 2026-12-06 |
| [080](./080-remove-gcp-functions.md) | GCP Functions（check-new-video）の廃止 | 採用 | 2026-12-06 |

## ADRのフォーマット

各ADRは以下の構成で記述しています：

1. **議論の背景**: 決定が必要になった理由、要件、制約
2. **選択肢と結論**: 検討した選択肢の一覧と最終結論
3. **各選択肢の比較表**: 複数の観点での比較
4. **結論を導いた重要な観点**: 決定の根拠となった主要な考慮点
5. **帰結**: トレードオフ、影響、将来の見直し条件
6. **各選択肢の説明**: 各選択肢の詳細と採用/不採用の理由

## ステータスの定義

| ステータス | 説明 |
|-----------|------|
| 提案 | 議論中、まだ決定されていない |
| 採用 | 決定され、実装に移行可能（または実装済み） |
| 廃止 | 別の決定により置き換えられた |
| 保留 | 追加情報待ち、または優先度低下 |

## 新しいADRの作成

新しいアーキテクチャ決定を記録する場合：

1. 次の連番でファイルを作成: `XXX-title-in-kebab-case.md`
2. 上記フォーマットに従って記述
3. このREADME.mdの一覧に追加
