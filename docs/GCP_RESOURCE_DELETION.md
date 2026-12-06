# GCP リソース削除手順（check-new-video 廃止）

`packages/gcp-functions/check-new-video` の廃止（[ADR-080](adr/080-remove-gcp-functions.md)）に伴い、
未使用となった GCP リソースを削除する手順と実施記録です。

> **2026-12-06 に実施済み**。実施結果は「[5. 実施記録](#5-実施記録2026-12-06)」を参照。
> 以下は再現手順と、復旧する場合の確認用として残しています。

> **重要**: この手順は破壊的操作です。実行前に必ず「削除しないリソース」の節を確認し、
> 対象プロジェクトが正しいことを確認してください。

## 0. 前提

```bash
# gcloud のログインとプロジェクト設定
gcloud auth login
export GOOGLE_CLOUD_PROJECT="my-hobby-cloud-lab"   # 実際のプロジェクトIDに置き換え
gcloud config set project $GOOGLE_CLOUD_PROJECT
```

対象リージョン: `asia-northeast1`（東京）

gcloud CLI が無い環境では、`cloud-platform` スコープの OAuth トークン（`packages/local/token.pickle`）で
REST API を直接叩いても同じ操作ができます（2026-12-06 の削除はこの方法で実施）。

---

## 削除しないリソース（継続利用）

以下はローカル PC（`packages/local/`）が引き続き利用するため **削除しないでください**。

| リソース | 理由 |
|---|---|
| Firestore の `processed_videos` コレクション | ローカルの `FirestoreClient` が重複防止・状態管理で利用 |
| OAuth クライアント（`client_secrets.json` の元） | ローカルの YouTube Data API / Vertex AI 認証で利用 |
| Vertex AI（Gemini）/ YouTube Data API / Firestore API | ローカルが直接利用 |
| Firebase 用 SA・App Engine 既定 SA・Compute 既定 SA | Firestore / Firebase の動作に必要 |
| 他プロジェクトの Cloud Run（`sf6-data-dojo` / `prefecture-typing-game`） | 同一プロジェクトに同居 |
| Artifact Registry の `container-analysis-*` トピック | Artifact Registry が自動管理 |

---

## 1. 現状の一覧確認

削除前に、実際に存在するリソース名を確認します（ドキュメントと実際の名前が異なる場合があるため）。

```bash
# Cloud Scheduler ジョブ
gcloud scheduler jobs list --location=asia-northeast1 --project=$GOOGLE_CLOUD_PROJECT

# Cloud Functions（Gen2 は Cloud Run としても表示される）
gcloud functions list --project=$GOOGLE_CLOUD_PROJECT

# Pub/Sub トピック / サブスクリプション
gcloud pubsub topics list --project=$GOOGLE_CLOUD_PROJECT
gcloud pubsub subscriptions list --project=$GOOGLE_CLOUD_PROJECT

# Secret Manager シークレット
gcloud secrets list --project=$GOOGLE_CLOUD_PROJECT

# サービスアカウント
gcloud iam service-accounts list --project=$GOOGLE_CLOUD_PROJECT
```

---

## 2. 削除手順（依存関係の順）

### 2.1 Cloud Scheduler ジョブ（最初に削除）

定期実行を止めるため、最初に削除します。ジョブ名は `check-new-video-schedule`（旧ドキュメントでは `check-new-video-job` の記載もあり）。上記の一覧で確認してください。

```bash
gcloud scheduler jobs delete check-new-video-schedule \
    --location=asia-northeast1 \
    --project=$GOOGLE_CLOUD_PROJECT
```

### 2.2 Cloud Function（Gen2）

```bash
gcloud functions delete check-new-video \
    --region=asia-northeast1 \
    --gen2 \
    --project=$GOOGLE_CLOUD_PROJECT
```

Gen2 は Cloud Run サービスとしてデプロイされるため、このコマンドで裏側の Cloud Run サービスも削除されます。

### 2.3 Pub/Sub サブスクリプション

候補: `new-video-trigger` / `sf6-video-process-sub`（ADR-036 以降は未使用）。
2026-12-06 の実測では **サブスクリプションは 0 件**だったため、この手順は不要でした。

```bash
gcloud pubsub subscriptions delete new-video-trigger \
    --project=$GOOGLE_CLOUD_PROJECT

gcloud pubsub subscriptions delete sf6-video-process-sub \
    --project=$GOOGLE_CLOUD_PROJECT
```

### 2.4 Pub/Sub トピック

候補: `sf6-new-video`（deploy.sh の `PUBSUB_TOPIC`）。サブスクリプション削除後にトピックを削除します。

```bash
gcloud pubsub topics delete sf6-new-video \
    --project=$GOOGLE_CLOUD_PROJECT
```

### 2.5 Secret Manager シークレット

check-new-video 専用の 3 シークレットを削除します。ローカル PC は Secret Manager を使わずローカルの `client_secrets.json` / `token.pickle` で認証するため、削除しても影響ありません。
Secret Manager は 30 日間のソフト削除期間があり、その間は復元できます。

```bash
gcloud secrets delete youtube-refresh-token --project=$GOOGLE_CLOUD_PROJECT
gcloud secrets delete youtube-client-id     --project=$GOOGLE_CLOUD_PROJECT
gcloud secrets delete youtube-client-secret --project=$GOOGLE_CLOUD_PROJECT
```

### 2.6 サービスアカウント

```bash
gcloud iam service-accounts delete \
    check-new-video-sa@${GOOGLE_CLOUD_PROJECT}.iam.gserviceaccount.com \
    --project=$GOOGLE_CLOUD_PROJECT

gcloud iam service-accounts delete \
    cloud-scheduler-invoker@${GOOGLE_CLOUD_PROJECT}.iam.gserviceaccount.com \
    --project=$GOOGLE_CLOUD_PROJECT
```

> サービスアカウント削除により、これらの SA に紐づく IAM バインディング（プロジェクトレベル・シークレットレベル）も解除されます。

### 2.7 （オプション）Firestore コレクション

**通常は不要です。** ローカル PC が `processed_videos` を引き続き利用するため残します。

ローカルの Firestore 利用も完全にやめる場合のみ、Firebase Console で `processed_videos` コレクションを手動削除してください（gcloud CLI ではコレクション削除できないため）。

### 2.8 （オプション）未使用 API の無効化

**このプロジェクトでは実施しないでください。** 同一プロジェクトに別プロジェクトの Cloud Run
サービス（`sf6-data-dojo` / `prefecture-typing-game`）が同居しているため、`run.googleapis.com` などの
無効化はそれらを停止させます。

check-new-video 専用だった API のみ無効化できます。**ローカル PC が使う API は有効のまま残してください。**

```bash
# 他の Cloud Run サービスが同居している場合は無効化しない
# gcloud services disable cloudfunctions.googleapis.com  --project=$GOOGLE_CLOUD_PROJECT
# gcloud services disable cloudscheduler.googleapis.com  --project=$GOOGLE_CLOUD_PROJECT
# gcloud services disable secretmanager.googleapis.com   --project=$GOOGLE_CLOUD_PROJECT
# gcloud services disable cloudbuild.googleapis.com      --project=$GOOGLE_CLOUD_PROJECT
# gcloud services disable run.googleapis.com             --project=$GOOGLE_CLOUD_PROJECT
# gcloud services disable pubsub.googleapis.com          --project=$GOOGLE_CLOUD_PROJECT

# 残す（ローカル PC が利用）
# - firestore.googleapis.com    : 重複防止・キュー
# - aiplatform.googleapis.com   : Vertex AI (Gemini)
# - YouTube Data API v3         : チャプター更新
```

---

## 3. 削除後の検証

```bash
# すべて空になっていることを確認
gcloud scheduler jobs list --location=asia-northeast1 --project=$GOOGLE_CLOUD_PROJECT
gcloud functions list --project=$GOOGLE_CLOUD_PROJECT
gcloud pubsub topics list --project=$GOOGLE_CLOUD_PROJECT
gcloud pubsub subscriptions list --project=$GOOGLE_CLOUD_PROJECT
gcloud secrets list --project=$GOOGLE_CLOUD_PROJECT
gcloud iam service-accounts list --project=$GOOGLE_CLOUD_PROJECT
```

想定される結果:

- Scheduler / Functions / Secrets は 0 件
- Pub/Sub トピックは `container-analysis-*` のみ残る
- サービスアカウントは既定 SA（appspot / compute / firebase-adminsdk）のみ残る
- Cloud Run サービスは他プロジェクトの 2 件のみ残る

---

## 4. コンソール（UI）での代替手順

各リソースは Google Cloud Console からも削除できます：

| リソース | コンソールの場所 |
|---------|-----------------|
| Cloud Scheduler | Cloud Scheduler → 該当ジョブ → 削除 |
| Cloud Functions | Cloud Functions → `check-new-video` → 削除 |
| Pub/Sub | Pub/Sub → トピック / サブスクリプション → 削除 |
| Secret Manager | Security → Secret Manager → 各シークレット → 削除 |
| サービスアカウント | IAM & Admin → サービスアカウント → 削除 |
| API | API とサービス → 有効な API → 該当 API → 無効にする |

---

## 5. 実施記録（2026-12-06）

`cloud-platform` スコープの OAuth トークンで REST API を直接呼び、次の順で削除しました。

| リソース | 識別子 | 結果 |
|---|---|---|
| Cloud Scheduler | `check-new-video-schedule`（asia-northeast1） | 削除 |
| Cloud Functions（Gen2） | `check-new-video`（asia-northeast1） | 削除 |
| Cloud Run | `check-new-video`（Function の裏側） | 削除（Function 削除に追随） |
| Pub/Sub トピック | `sf6-new-video` | 削除 |
| Pub/Sub サブスクリプション | （なし） | 対象なし（0 件） |
| Secret Manager | `youtube-client-id` / `youtube-client-secret` / `youtube-refresh-token` | 削除 |
| サービスアカウント | `check-new-video-sa` / `cloud-scheduler-invoker` | 削除 |

削除後の確認結果:

- Scheduler: 0 件
- Functions: 0 件
- Cloud Run: `sf6-data-dojo` / `prefecture-typing-game` の 2 件のみ残存
- Pub/Sub トピック: `container-analysis-*` 4 件のみ残存
- Secret Manager: 0 件
- サービスアカウント: `appspot` / `compute@developer` / `firebase-adminsdk-fbsvc` の 3 件のみ残存
- Firestore `processed_videos`: 残存を確認（ローカルが継続利用）

---

## 補足

- Cloud Logging のログはリソース削除後も保持期間（既定 30 日）経過で自動削除されるため、手動削除は不要です。
- `docs/architecture.drawio` の GCP ブロックは、Firestore と「Google Cloud APIs」の説明だけに更新しました
  （Scheduler / Functions / Pub/Sub / Secret Manager のアイコンとセルを除去）。
- Secret Manager のシークレットは 30 日間のソフト削除期間内であれば `gcloud secrets undelete` で復元できます。
