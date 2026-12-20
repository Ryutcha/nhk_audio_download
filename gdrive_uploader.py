import argparse
import json
import os
from typing import Set

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SCOPES = ["https://www.googleapis.com/auth/drive"]


def get_drive_service(
    credentials_path: str = os.path.join(BASE_DIR, "credentials.json"),
    token_path: str = os.path.join(BASE_DIR, "token.json"),
):
    """OAuth2 認証を行い、Google Drive API サービスを返す。初回のみブラウザが開く。"""
    creds = None
    if os.path.exists(token_path):
        creds = Credentials.from_authorized_user_file(token_path, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except RefreshError:
                print("保存済みトークンの有効期限が切れていたため、再認証を開始します...", flush=True)
                creds = None
        if not creds or not creds.valid:
            if not os.path.exists(credentials_path):
                raise FileNotFoundError(
                    f"OAuthクライアント秘密鍵ファイルが見つかりません: {credentials_path}\n"
                    "SETUP_GUIDE.md の手順に沿って credentials.json を配置してください。"
                )
            flow = InstalledAppFlow.from_client_secrets_file(credentials_path, SCOPES)
            creds = flow.run_local_server(port=0)

        with open(token_path, "w", encoding="utf-8") as token_file:
            token_file.write(creds.to_json())

    return build("drive", "v3", credentials=creds, cache_discovery=False)


def list_existing_filenames(service, folder_id: str, depth: int = 0) -> Set[str]:
    """指定フォルダ（サブフォルダ含む）内に存在するファイル名の集合を返す。"""
    names: Set[str] = set()
    page_token = None
    while True:
        resp = (
            service.files()
            .list(
                q=f"'{folder_id}' in parents and trashed = false",
                fields="nextPageToken, files(id, name, mimeType)",
                pageSize=200,
                pageToken=page_token,
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
            )
            .execute()
        )
        for f in resp.get("files", []):
            if f.get("mimeType") == "application/vnd.google-apps.folder" and depth < 2:
                names.update(list_existing_filenames(service, f["id"], depth + 1))
            else:
                names.add(f["name"])
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return names


def upload_file(service, local_path: str, folder_id: str) -> str:
    """ローカルの MP3 ファイルを Google Drive フォルダへアップロードし、ファイルIDを返す。"""
    filename = os.path.basename(local_path)
    metadata = {"name": filename, "parents": [folder_id]}
    media = MediaFileUpload(local_path, mimetype="audio/mpeg", resumable=True)
    created = (
        service.files()
        .create(
            body=metadata,
            media_body=media,
            fields="id",
            supportsAllDrives=True,
        )
        .execute()
    )
    return created["id"]


def _load_folder_id_from_config() -> str:
    cfg_path = os.path.join(BASE_DIR, "config.json")
    if os.path.exists(cfg_path):
        with open(cfg_path, "r", encoding="utf-8") as f:
            return json.load(f).get("gdrive_folder_id", "")
    return ""


def main():
    parser = argparse.ArgumentParser(description="Google Drive OAuth認証・MP3同期ツール")
    parser.add_argument("--auth-only", action="store_true", help="初回認証テストのみ実行する")
    parser.add_argument("--sync-dir", help="指定フォルダ内の未アップロードMP3をすべてアップロードする")
    parser.add_argument("--folder-id", help="アップロード先の Google Drive フォルダID")
    args = parser.parse_args()

    service = get_drive_service()
    folder_id = args.folder_id or _load_folder_id_from_config()

    if args.auth_only or not args.sync_dir:
        print("Google Drive 認証に成功しました（token.json を保存済み）！")
        if folder_id:
            existing = list_existing_filenames(service, folder_id)
            print(f"対象フォルダの確認OK: 現在 {len(existing)} 件のファイルがあります。")
        return

    if not folder_id:
        raise ValueError("アップロード先の gdrive_folder_id を config.json または --folder-id で指定してください。")

    existing = list_existing_filenames(service, folder_id)
    uploaded = 0
    skipped = 0

    for name in sorted(os.listdir(args.sync_dir)):
        if not name.lower().endswith(".mp3"):
            continue
        if name in existing:
            skipped += 1
            continue
        local_path = os.path.join(args.sync_dir, name)
        print(f"アップロード中: {name}")
        upload_file(service, local_path, folder_id)
        existing.add(name)
        uploaded += 1

    print(f"同期完了 | アップロード: {uploaded}件 / スキップ: {skipped}件")


if __name__ == "__main__":
    main()
