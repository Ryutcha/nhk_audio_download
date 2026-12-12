# 自動化 & Streamlit Webプレイヤー セットアップガイド

このガイドに沿って一度だけ設定すれば、以降は **毎週の自動ダウンロード → Google Drive へ自動アップロード → スマホ・PCのWebブラウザからいつでも再生** が全自動で回ります（パソコン版 Google ドライブのインストールは不要です）。

---

## ステップ1：Google Drive のフォルダIDを確認する

1. ブラウザで Google Drive を開き、音声を保存しているフォルダ（または新規作成した `nhk_audio` フォルダ）を開きます。
2. URL の末尾にある **フォルダID** をメモします。
   - 例：`https://drive.google.com/drive/folders/1AbCdEfGhIjKlMnOpQrStUvWxYz` → **`1AbCdEfGhIjKlMnOpQrStUvWxYz`**

---

## ステップ2：Google Cloud の設定（1つのプロジェクトで2つの鍵を作成）

[Google Cloud Console](https://console.cloud.google.com/) にログインし、新しいプロジェクトを作成（例：`nhk-radio-player`）します。
その後、左メニュー **「APIとサービス」→「ライブラリ」** から **Google Drive API** を検索して **「有効にする」** をクリックします。

### 2-A. 自動アップロード用（OAuth クライアントID）
1. 左メニュー **「APIとサービス」→「OAuth 同意画面」**（または「Google Auth Platform」）を開く。
   - ユーザータイプ：**外部**
   - アプリ名：`NHK Radio Uploader`、サポートメール・連絡先メール：自分の Gmail を入力して保存。
   - **「対象（Audience）」タブ** で **「アプリを公開（本番環境）」** ボタンをクリック（7日ごとの再ログインを防ぐため）。
2. 左メニュー **「クライアント」**（または「認証情報」→「+ 認証情報を作成」→「OAuth クライアント ID」）をクリック：
   - アプリケーションの種類：**デスクトップ アプリ**
   - 名前：`nhk-pc-uploader` → 作成。
3. 作成後に **「JSON をダウンロード」** をクリックし、ファイル名を **`credentials.json`** にリネームしてこのプロジェクトフォルダ直下に置きます。

### 2-B. Streamlit 再生用（サービスアカウント・読み取り専用）
1. 左メニュー **「IAMと管理」→「サービス アカウント」** → **「+ サービス アカウントを作成」**
   - 名前：`nhk-reader` →「完了」。
2. 作成したサービスアカウントをクリック → **「キー」タブ →「鍵を追加」→「新しい鍵を作成」→「JSON」** を選んでダウンロードします。
3. JSON 内の `client_email`（例：`nhk-reader@xxxx.iam.gserviceaccount.com`）をコピーします。
4. ブラウザの Google Drive でステップ1のフォルダを右クリック → **「共有」** → コピーした `client_email` を **「閲覧者」** として追加します。

---

## ステップ3：PC側（自動アップロード）の初回設定

1. `config.example.json` をコピーして `config.json` を作成し、`gdrive_folder_id` にステップ1のフォルダIDを設定します：
   ```json
   {
     "output_dir": "audio",
     "skip_existing": true,
     "min_existing_size_kb": 100,
     "gdrive_upload": true,
     "gdrive_folder_id": "ここにGoogle DriveフォルダIDを設定",
     "delete_local_after_upload": true
   }
   ```
   ※ `delete_local_after_upload` を `true` にすると、Google Drive へアップロード完了後にPC側のMP3を自動削除します（PCに残したい場合は `false`）。

2. 初回だけブラウザ認証を実行します：
   ```powershell
   python gdrive_uploader.py --auth-only
   ```
   - ブラウザが開いて「このアプリはGoogleで確認されていません」と出た場合は **「詳細」→「NHK Radio Uploader（安全ではないページ）に移動」→「続行」** をクリックします。
   - 認証が完了すると `token.json` が保存され、以降は完全自動でアップロードされます。

---

## ステップ4：Streamlit Community Cloud にデプロイする

1. [Streamlit Community Cloud](https://share.streamlit.io/) に GitHub アカウントでログインします。
2. **「Create app」→「Deploy a public app from GitHub」**（Private リポジトリでも無料デプロイ可能）をクリックし、以下を選択：
   - **Repository**: `Ryutcha/nhk_audio_download`
   - **Branch**: `master`
   - **Main file path**: `app.py`
3. **「Advanced settings...」→「Secrets」** に以下の形式で貼り付けてデプロイします：

```toml
APP_PASSWORD = "ここに自分だけのパスワード"
GDRIVE_FOLDER_ID = "ステップ1のフォルダID"

[gcp_service_account]
type = "service_account"
project_id = "2-BのJSONのproject_id"
private_key_id = "2-BのJSONのprivate_key_id"
private_key = "2-BのJSONのprivate_key"
client_email = "2-BのJSONのclient_email"
client_id = "2-BのJSONのclient_id"
auth_uri = "https://accounts.google.com/o/oauth2/auth"
token_uri = "https://oauth2.googleapis.com/token"
auth_provider_x509_cert_url = "https://www.googleapis.com/oauth2/v1/certs"
client_x509_cert_url = "2-BのJSONのclient_x509_cert_url"
```

---

## ステップ5：Windows タスクスケジューラに登録する

PowerShell でこのフォルダを開き、以下を1回実行するだけです（デフォルト：毎週日曜 21:00）：

```powershell
.\setup_scheduler.ps1
```

曜日や時刻を変えたい場合：
```powershell
.\setup_scheduler.ps1 -DayOfWeek Saturday -Time "22:00"
```
