# 自動化 & Streamlit Webプレイヤー セットアップガイド

このガイドに沿って一度だけ設定すれば、以降は **毎週の自動ダウンロード → Google Drive 自動同期 → スマホ・PCのWebブラウザからいつでも再生** が全自動で回ります。

---

## 全体構成

1. **自宅PC（Windows タスクスケジューラ）**: 毎週自動で `main.py` を実行し、未取得の放送回だけを MP3 保存
2. **Google Drive for Desktop**: PC上の同期フォルダに保存された MP3 を自動で Google Drive にアップロード
3. **Streamlit Community Cloud（無料）**: パスワード認証付き Web アプリ（`app.py`）が Google Drive から音声を読み込んで再生

---

## ステップ1：Google Drive の保存先フォルダを作る

1. PC に **[パソコン版 Google ドライブ（Google Drive for Desktop）](https://www.google.com/intl/ja/drive/download/)** をインストールしてログインします（既に導入済みならスキップ）。
2. Google Drive 上（例：`G:\マイドライブ\nhk_audio`）に音声保存用のフォルダを作成します。
   - すでにダウンロード済みの `.mp3` ファイルがあれば、このフォルダにまとめて移動しておくとすぐに Web から聴けます。
3. ブラウザで Google Drive を開き、作成したフォルダを開いたときの URL から **フォルダID** をメモします。
   - 例：`https://drive.google.com/drive/folders/1AbCdEfGhIjKlMnOpQrStUvWxYz` → **`1AbCdEfGhIjKlMnOpQrStUvWxYz`**
4. このフォルダのパスを、プロジェクト直下に `config.json` として作成します（`config.example.json` をコピーして編集）：

```json
{
  "output_dir": "G:\\マイドライブ\\nhk_audio",
  "skip_existing": true,
  "min_existing_size_kb": 100
}
```

※ Windows のパス区切り文字 `\` は JSON 内では `\\` と2つ重ねて書いてください。

---

## ステップ2：Google Cloud サービスアカウントを作成する（Streamlit 読み取り専用）

Streamlit Cloud が Google Drive の MP3 一覧・音声を読み込むための「読み取り専用アカウント」を作ります（トークン期限切れがないため一度設定すればずっと動きます）。

1. [Google Cloud Console](https://console.cloud.google.com/) にログインし、新しいプロジェクトを作成（例：`nhk-radio-player`）。
2. 左メニュー **「APIとサービス」→「ライブラリ」** から **Google Drive API** を検索し、**「有効にする」** をクリック。
3. 左メニュー **「IAMと管理」→「サービス アカウント」** → **「+ サービス アカウントを作成」**
   - 名前は適当でOK（例：`nhk-reader`）→「完了」。
4. 作成したサービスアカウントをクリック → **「キー」タブ →「鍵を追加」→「新しい鍵を作成」→「JSON」** を選んでダウンロードします。
   - ⚠️ この JSON ファイルは秘密鍵です。絶対に GitHub にはアップロードしないでください（`.gitignore` で除外済みです）。
5. JSON ファイルの中にある `client_email`（例：`nhk-reader@xxxx.iam.gserviceaccount.com`）をコピーします。
6. ブラウザの Google Drive で、ステップ1のフォルダを右クリック → **「共有」** → コピーした `client_email` を追加し、権限を **「閲覧者」** にして共有します。

---

## ステップ3：Streamlit Community Cloud にデプロイする

1. 変更を GitHub にプッシュします（`.gitignore` により `.mp3` や秘密鍵は自動で除外されます）：
   ```powershell
   git add .gitignore requirements.txt requirements-local.txt config.example.json main.py app.py run_download.bat setup_scheduler.ps1 SETUP_GUIDE.md .streamlit/config.toml .streamlit/secrets.toml.example
   git commit -m "Add Streamlit audio player and automation scripts"
   git push
   ```
2. [Streamlit Community Cloud](https://share.streamlit.io/) に GitHub アカウントでログインします。
3. **「Create app」→「Deploy a public app from GitHub」** をクリックし、以下を選択：
   - **Repository**: `Ryutta/nhk_audio_download`
   - **Branch**: `main`（またはお使いのブランチ）
   - **Main file path**: `app.py`
4. デプロイ画面の **「Advanced settings...」→「Secrets」**（またはデプロイ後に **Settings → Secrets**）に、以下の形式で貼り付けて保存します：

```toml
APP_PASSWORD = "ここに自分だけのパスワード"
GDRIVE_FOLDER_ID = "ステップ1でメモしたフォルダID"

[gcp_service_account]
type = "service_account"
project_id = "JSONファイルのproject_id"
private_key_id = "JSONファイルのprivate_key_id"
private_key = "JSONファイルのprivate_key（-----BEGIN PRIVATE KEY-----\n...\n-----END PRIVATE KEY-----\n）"
client_email = "JSONファイルのclient_email"
client_id = "JSONファイルのclient_id"
auth_uri = "https://accounts.google.com/o/oauth2/auth"
token_uri = "https://oauth2.googleapis.com/token"
auth_provider_x509_cert_url = "https://www.googleapis.com/oauth2/v1/certs"
client_x509_cert_url = "JSONファイルのclient_x509_cert_url"
```

5. 発行された URL（`https://xxxx.streamlit.app`）をスマホのホーム画面に追加しておけば、いつでもアプリ感覚で聴けます！

---

## ステップ4：Windows タスクスケジューラに登録する

PowerShell でこのフォルダを開き、以下を1回実行するだけです（デフォルト：毎週日曜 21:00）：

```powershell
.\setup_scheduler.ps1
```

曜日や時刻を変えたい場合はオプションで指定できます：

```powershell
.\setup_scheduler.ps1 -DayOfWeek Saturday -Time "22:00"
```

- PC がスリープ・電源オフだった場合でも、次回PCを起動したときに自動で実行されます（`StartWhenAvailable` 有効）。
- 実行ログは `logs/download_YYYY-MM-DD.log` に保存されます。
- 今すぐテスト実行したい場合：
  ```powershell
  Start-ScheduledTask -TaskName "NHK_Radio_Auto_Download"
  ```

---

## ローカルで今すぐ動作確認する

Google Drive 設定前でも、ローカルにある既存の `.mp3` ファイルでプレイヤーの画面を確認できます：

```powershell
streamlit run app.py
```
