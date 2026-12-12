import hmac
import io
import json
import os
import re
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import streamlit as st

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

st.set_page_config(
    page_title="NHKラジオ 音声プレイヤー",
    page_icon="🎧",
    layout="centered",
    initial_sidebar_state="collapsed",
)


# ---------------------------------------------------------------------------
# Secrets & 認証
# ---------------------------------------------------------------------------
def get_secret(key: str, default=None):
    try:
        if key in st.secrets:
            return st.secrets[key]
    except Exception:
        pass
    return os.environ.get(key, default)


def check_password() -> bool:
    expected_pw = get_secret("APP_PASSWORD")
    if not expected_pw:
        # ローカル動作確認用（Secrets未設定時は認証スキップし警告表示）
        return True

    if st.session_state.get("authenticated"):
        return True

    st.title("🎧 NHKラジオ 音声プレイヤー")
    st.caption("個人利用専用のプレイヤーです。パスワードを入力してください。")

    with st.form("login_form"):
        pw = st.text_input("パスワード", type="password", placeholder="パスワードを入力")
        submitted = st.form_submit_button("ログイン", use_container_width=True, type="primary")

    if submitted:
        if hmac.compare_digest(str(pw), str(expected_pw)):
            st.session_state["authenticated"] = True
            st.rerun()
        else:
            st.error("パスワードが正しくありません。")

    return False


# ---------------------------------------------------------------------------
# ファイル名パーサー
# ---------------------------------------------------------------------------
DATE_PATTERN = re.compile(r"^(\d{1,2})月(\d{1,2})日")

FOLDER_TO_PROGRAM = {
    "Business_English": "ラジオビジネス英語",
    "eikaiwa_time_trial": "英会話タイムトライアル",
    "eikaiwa_time_trial_2024": "英会話タイムトライアル",
    "trial": "英会話タイムトライアル",
    "gendai_eigo": "現代英語",
    "gendai": "現代英語",
    "radio_eikaiwa": "ラジオ英会話",
    "eikaiwa": "ラジオ英会話",
    "mainichi_chugokugo": "まいにち中国語",
}


def parse_episode_filename(filename: str, parent_folder: str = "") -> Dict[str, str]:
    stem = filename[:-4] if filename.lower().endswith(".mp3") else filename
    parts = stem.split("_", 2)

    # 旧形式（例: Business_English/10月10日.mp3）のようにファイル名が日付で始まる場合は親フォルダを番組名にする
    if len(parts) == 1 or DATE_PATTERN.match(parts[0]):
        program = FOLDER_TO_PROGRAM.get(parent_folder, parent_folder) if parent_folder else "その他"
        date_str = parts[0]
        episode = "_".join(parts[1:]) if len(parts) > 1 else ""
    else:
        program = parts[0]
        date_str = parts[1] if len(parts) >= 2 else ""
        episode = parts[2] if len(parts) >= 3 else ""

    month, day = 0, 0
    m = DATE_PATTERN.match(date_str)
    if m:
        month, day = int(m.group(1)), int(m.group(2))

    return {
        "program": program,
        "date_str": date_str,
        "episode": episode,
        "month": month,
        "day": day,
    }


def format_size(size_bytes: int) -> str:
    if size_bytes <= 0:
        return "-"
    mb = size_bytes / (1024 * 1024)
    if mb >= 1:
        return f"{mb:.1f} MB"
    return f"{size_bytes / 1024:.0f} KB"


# ---------------------------------------------------------------------------
# Google Drive / ローカル ストレージ読み込み
# ---------------------------------------------------------------------------
def is_gdrive_configured() -> bool:
    try:
        return "gcp_service_account" in st.secrets and bool(get_secret("GDRIVE_FOLDER_ID"))
    except Exception:
        return False


def _build_gdrive_service():
    from google.oauth2 import service_account
    from googleapiclient.discovery import build

    sa_info = dict(st.secrets["gcp_service_account"])
    creds = service_account.Credentials.from_service_account_info(
        sa_info,
        scopes=["https://www.googleapis.com/auth/drive.readonly"],
    )
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def _list_gdrive_folder_recursive(service, folder_id: str, depth: int = 0, parent_folder: str = "") -> List[Dict]:
    items: List[Dict] = []
    page_token = None

    while True:
        resp = (
            service.files()
            .list(
                q=f"'{folder_id}' in parents and trashed = false",
                fields="nextPageToken, files(id, name, mimeType, size, modifiedTime)",
                pageSize=200,
                pageToken=page_token,
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
            )
            .execute()
        )
        for f in resp.get("files", []):
            mime = f.get("mimeType", "")
            name = f.get("name", "")
            if mime == "application/vnd.google-apps.folder" and depth < 2:
                items.extend(_list_gdrive_folder_recursive(service, f["id"], depth + 1, parent_folder=name))
            elif name.lower().endswith(".mp3"):
                parsed = parse_episode_filename(name, parent_folder=parent_folder)
                mod_str = f.get("modifiedTime", "")
                try:
                    mod_ts = datetime.fromisoformat(mod_str.replace("Z", "+00:00")).timestamp()
                except Exception:
                    mod_ts = 0.0
                items.append(
                    {
                        "id": f["id"],
                        "name": name,
                        "size": int(f.get("size", 0)),
                        "modified_ts": mod_ts,
                        "source": "gdrive",
                        **parsed,
                    }
                )
        page_token = resp.get("nextPageToken")
        if not page_token:
            break

    return items


@st.cache_data(ttl=300, show_spinner="Google Drive から音声一覧を取得中...")
def list_gdrive_episodes(folder_id: str) -> List[Dict]:
    service = _build_gdrive_service()
    return _list_gdrive_folder_recursive(service, folder_id)


@st.cache_data(ttl=3600, max_entries=15, show_spinner="音声を読み込み中...")
def fetch_gdrive_audio(file_id: str) -> bytes:
    from googleapiclient.http import MediaIoBaseDownload

    service = _build_gdrive_service()
    request = service.files().get_media(fileId=file_id, supportsAllDrives=True)
    buf = io.BytesIO()
    downloader = MediaIoBaseDownload(buf, request, chunksize=2 * 1024 * 1024)
    done = False
    while not done:
        _, done = downloader.next_chunk()
    return buf.getvalue()


def _get_local_audio_dir() -> str:
    config_path = os.path.join(BASE_DIR, "config.json")
    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            out_dir = cfg.get("output_dir")
            if out_dir:
                resolved = out_dir if os.path.isabs(out_dir) else os.path.join(BASE_DIR, out_dir)
                if os.path.isdir(resolved):
                    return resolved
        except Exception:
            pass
    return BASE_DIR


@st.cache_data(ttl=60, show_spinner="ローカルの音声一覧を読み込み中...")
def list_local_episodes(audio_dir: str) -> List[Dict]:
    items: List[Dict] = []
    for root, dirs, files in os.walk(audio_dir):
        # venv や .git などを除外
        dirs[:] = [d for d in dirs if d not in {".git", "venv", ".venv", "__pycache__", "chromedriver-win64", "logs"}]
        parent_folder = "" if os.path.abspath(root) == os.path.abspath(audio_dir) else os.path.basename(root)
        for name in files:
            if not name.lower().endswith(".mp3"):
                continue
            full_path = os.path.join(root, name)
            stat = os.stat(full_path)
            parsed = parse_episode_filename(name, parent_folder=parent_folder)
            items.append(
                {
                    "id": full_path,
                    "name": name,
                    "size": stat.st_size,
                    "modified_ts": stat.st_mtime,
                    "source": "local",
                    **parsed,
                }
            )
    return items


def load_audio_bytes(item: Dict) -> bytes:
    if item["source"] == "gdrive":
        return fetch_gdrive_audio(item["id"])
    with open(item["id"], "rb") as f:
        return f.read()


# ---------------------------------------------------------------------------
# メイン画面
# ---------------------------------------------------------------------------
def main():
    if not check_password():
        return

    use_gdrive = is_gdrive_configured()

    # ヘッダー
    col_title, col_refresh = st.columns([4, 1])
    with col_title:
        st.title("🎧 NHKラジオ")
    with col_refresh:
        st.write("")
        if st.button("🔄 更新", use_container_width=True):
            st.cache_data.clear()
            st.rerun()

    if not get_secret("APP_PASSWORD"):
        st.info("ローカルモードで動作中です（Streamlit Cloud デプロイ時は Secrets に `APP_PASSWORD` を設定してください）。")

    # 音声一覧取得
    try:
        if use_gdrive:
            folder_id = str(get_secret("GDRIVE_FOLDER_ID"))
            episodes = list_gdrive_episodes(folder_id)
            source_label = "Google Drive"
        else:
            local_dir = _get_local_audio_dir()
            episodes = list_local_episodes(local_dir)
            source_label = f"ローカル ({local_dir})"
    except Exception as e:
        st.error(f"音声一覧の取得に失敗しました: {e}")
        return

    if not episodes:
        st.warning(f"{source_label} に MP3 ファイルが見つかりませんでした。")
        return

    # 番組一覧を集計
    program_counts: Dict[str, int] = {}
    for ep in episodes:
        p = ep["program"]
        program_counts[p] = program_counts.get(p, 0) + 1
    programs = sorted(program_counts.keys())

    # フィルターUI（ワンタップで番組を切り替えられるピルボタン）
    program_options = ["すべて"] + programs
    selected_program = st.pills(
        "番組で絞り込み",
        options=program_options,
        default="すべて",
        format_func=lambda x: f"すべて ({len(episodes)})" if x == "すべて" else f"{x} ({program_counts[x]})",
    )
    if not selected_program:
        selected_program = "すべて"

    col_search, col_sort = st.columns([2, 1])
    with col_search:
        query = st.text_input("キーワード検索", placeholder="例: 12月, DAY, 復習", label_visibility="collapsed")
    with col_sort:
        sort_order = st.selectbox(
            "並び順",
            options=["新しい順", "古い順", "ファイル名順"],
            label_visibility="collapsed",
        )

    # フィルタリング
    filtered = episodes
    if selected_program != "すべて":
        filtered = [e for e in filtered if e["program"] == selected_program]
    if query.strip():
        q_lower = query.strip().lower()
        filtered = [e for e in filtered if q_lower in e["name"].lower()]

    # ソート
    if sort_order == "新しい順":
        filtered.sort(key=lambda e: (e["modified_ts"], e["month"], e["day"], e["name"]), reverse=True)
    elif sort_order == "古い順":
        filtered.sort(key=lambda e: (e["modified_ts"], e["month"], e["day"], e["name"]))
    else:
        filtered.sort(key=lambda e: e["name"])

    # 選択中のエピソードの再生エリア
    selected_id = st.session_state.get("selected_episode_id")
    selected_idx: Optional[int] = None
    if selected_id:
        for idx, ep in enumerate(filtered):
            if ep["id"] == selected_id:
                selected_idx = idx
                break

    if selected_idx is not None:
        current = filtered[selected_idx]
        with st.container(border=True):
            title_sub = f" {current['episode']}" if current["episode"] else ""
            st.markdown(f"**▶ 再生中: {current['program']}**")
            st.caption(f"{current['date_str']}{title_sub}  |  {format_size(current['size'])}")

            try:
                audio_bytes = load_audio_bytes(current)
                st.audio(audio_bytes, format="audio/mp3", autoplay=True)
            except Exception as e:
                st.error(f"音声の読み込みに失敗しました: {e}")
                audio_bytes = None

            nav_prev, nav_next, nav_dl = st.columns([1, 1, 1])
            with nav_prev:
                if st.button("⏮ 前の回", disabled=(selected_idx <= 0), use_container_width=True):
                    st.session_state["selected_episode_id"] = filtered[selected_idx - 1]["id"]
                    st.rerun()
            with nav_next:
                if st.button("次の回 ⏭", disabled=(selected_idx >= len(filtered) - 1), use_container_width=True):
                    st.session_state["selected_episode_id"] = filtered[selected_idx + 1]["id"]
                    st.rerun()
            with nav_dl:
                if audio_bytes is not None:
                    st.download_button(
                        "⬇ 保存",
                        data=audio_bytes,
                        file_name=current["name"],
                        mime="audio/mpeg",
                        use_container_width=True,
                    )

    st.caption(f"表示中: {len(filtered)} 件 / ソース: {source_label}")

    # ページネーション
    page_size = 20
    total_pages = max(1, (len(filtered) + page_size - 1) // page_size)
    page = st.session_state.get("page", 1)
    if page > total_pages:
        page = 1

    start = (page - 1) * page_size
    end = start + page_size
    page_items = filtered[start:end]

    for ep in page_items:
        is_playing = ep["id"] == selected_id
        label_date = f"{ep['date_str']} " if ep["date_str"] else ""
        label_ep = ep["episode"] if ep["episode"] else ep["name"]
        prefix = "🔊 " if is_playing else "▶ "

        col_info, col_btn = st.columns([4, 1])
        with col_info:
            st.markdown(f"**{ep['program']}** · {label_date}{label_ep}")
            st.caption(format_size(ep["size"]))
        with col_btn:
            if st.button(
                "再生中" if is_playing else f"{prefix}聴く",
                key=f"play_{ep['id']}",
                type="primary" if is_playing else "secondary",
                use_container_width=True,
            ):
                st.session_state["selected_episode_id"] = ep["id"]
                st.rerun()
        st.divider()

    if total_pages > 1:
        p_prev, p_info, p_next = st.columns([1, 2, 1])
        with p_prev:
            if st.button("← 前ページ", disabled=(page <= 1), use_container_width=True):
                st.session_state["page"] = page - 1
                st.rerun()
        with p_info:
            st.markdown(f"<div style='text-align:center; padding-top:6px;'>{page} / {total_pages} ページ</div>", unsafe_allow_html=True)
        with p_next:
            if st.button("次ページ →", disabled=(page >= total_pages), use_container_width=True):
                st.session_state["page"] = page + 1
                st.rerun()


if __name__ == "__main__":
    main()
