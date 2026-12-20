import argparse
import json
import logging
import os
import re
import subprocess
import sys
from datetime import datetime
from time import sleep
from xml.sax.saxutils import escape as xml_escape

from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By

import dl

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# 5つの番組のURLと名称のリスト
PROGRAMS = [
    {"name": "ラジオ英会話", "url": "https://www.nhk.or.jp/radio/ondemand/detail.html?p=PMMJ59J6N2_01"},
    {"name": "英会話タイムトライアル", "url": "https://www.nhk.or.jp/radio/ondemand/detail.html?p=8Z6XJ6J415_01"},
    {"name": "現代英語", "url": "https://www.nhk.or.jp/radio/ondemand/detail.html?p=77RQWQX1L6_01"},
    {"name": "ラジオビジネス英語", "url": "https://www.nhk.or.jp/radio/ondemand/detail.html?p=368315KKP8_01"},
    {"name": "まいにち中国語", "url": "https://www.nhk.or.jp/radio/ondemand/detail.html?p=983PKQPYN7_01"},
]


def load_config():
    config = {
        "output_dir": BASE_DIR,
        "skip_existing": True,
        "min_existing_size_kb": 100,
        "gdrive_upload": False,
        "gdrive_folder_id": "",
        "delete_local_after_upload": False,
    }
    config_path = os.path.join(BASE_DIR, "config.json")
    if os.path.exists(config_path):
        with open(config_path, "r", encoding="utf-8") as f:
            user_cfg = json.load(f)
            config.update(user_cfg)

    env_output_dir = os.environ.get("NHK_OUTPUT_DIR")
    if env_output_dir:
        config["output_dir"] = env_output_dir

    # 相対パスなら BASE_DIR 基準で解決
    if not os.path.isabs(config["output_dir"]):
        config["output_dir"] = os.path.join(BASE_DIR, config["output_dir"])

    return config


def setup_logging():
    log_dir = os.path.join(BASE_DIR, "logs")
    os.makedirs(log_dir, exist_ok=True)
    log_file = os.path.join(log_dir, f"download_{datetime.now().strftime('%Y-%m-%d')}.log")

    logger = logging.getLogger("nhk_downloader")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")

    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)

    return logger


def notify_windows(title: str, message: str):
    """Windows のトースト通知を表示する（失敗しても処理は継続）。"""
    if os.name != "nt":
        return
    try:
        safe_title = xml_escape(title)
        safe_msg = xml_escape(message)
        ps_script = (
            "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, "
            "ContentType = WindowsRuntime] | Out-Null; "
            "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, "
            "ContentType = WindowsRuntime] | Out-Null; "
            f"$xml = '<toast><visual><binding template=\"ToastText02\">"
            f"<text id=\"1\">{safe_title}</text>"
            f"<text id=\"2\">{safe_msg}</text>"
            "</binding></visual></toast>'; "
            "$doc = New-Object Windows.Data.Xml.Dom.XmlDocument; "
            "$doc.LoadXml($xml); "
            "$toast = New-Object Windows.UI.Notifications.ToastNotification $doc; "
            "$appId = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe'; "
            "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show($toast)"
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
            timeout=10,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except Exception:
        pass


def create_driver():
    options = webdriver.ChromeOptions()
    options.add_argument("--headless=new")
    options.add_argument("--incognito")
    options.add_argument("--disable-gpu")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument(
        "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36"
    )

    # Selenium Manager を優先して Chrome の自動アップデートに追従させる
    try:
        driver = webdriver.Chrome(options=options)
    except Exception:
        chromedriver_path = os.path.join(BASE_DIR, "chromedriver-win64", "chromedriver.exe")
        if os.path.exists(chromedriver_path):
            service = Service(executable_path=chromedriver_path)
            driver = webdriver.Chrome(service=service, options=options)
        else:
            raise

    driver.implicitly_wait(10)
    return driver


def main():
    parser = argparse.ArgumentParser(description="NHKラジオ語学番組 自動ダウンローダー")
    parser.add_argument("--output-dir", help="音声ファイルの保存先ディレクトリを上書き指定")
    parser.add_argument("--force", action="store_true", help="既存ファイルがあっても再ダウンロードする")
    args = parser.parse_args()

    logger = setup_logging()
    config = load_config()
    if args.output_dir:
        config["output_dir"] = os.path.abspath(args.output_dir)

    output_dir = config["output_dir"]
    skip_existing = config.get("skip_existing", True) and not args.force
    min_size_bytes = int(config.get("min_existing_size_kb", 100)) * 1024
    gdrive_upload = bool(config.get("gdrive_upload", False))
    gdrive_folder_id = str(config.get("gdrive_folder_id", "")).strip()
    delete_local_after_upload = bool(config.get("delete_local_after_upload", False))

    os.makedirs(output_dir, exist_ok=True)
    logger.info(
        f"ダウンロード開始 | 保存先: {output_dir} | 既DLスキップ: {skip_existing} | "
        f"Google Drive自動アップロード: {gdrive_upload}"
    )
    notify_windows("NHKラジオ取得を開始", "今週分のダウンロード＆Driveアップロードを実行しています...")

    drive_service = None
    remote_existing = set()
    if gdrive_upload:
        if not gdrive_folder_id:
            logger.error("config.json で gdrive_upload=true ですが gdrive_folder_id が未設定です。")
            return
        import gdrive_uploader

        drive_service = gdrive_uploader.get_drive_service()
        remote_existing = gdrive_uploader.list_existing_filenames(drive_service, gdrive_folder_id)
        logger.info(f"Google Drive 接続完了（既存ファイル: {len(remote_existing)}件）")

    downloaded = 0
    uploaded = 0
    skipped = 0
    failed = 0

    driver = create_driver()
    try:
        for program in PROGRAMS:
            name = program["name"]
            url = program["url"]
            logger.info(f"=== {name} の取得を開始します ===")

            try:
                driver.get(url)
                sleep(3)
                targets = driver.find_elements(By.CSS_SELECTOR, "section.section-detail div.program-archive-item")
            except Exception as e:
                logger.error(f"{name} のページ取得に失敗しました: {e}")
                failed += 1
                continue

            for target in targets:
                try:
                    s = target.find_element(By.CSS_SELECTOR, ".program-archive-link span.d1").text
                    index = s.find("日")
                    date_str = s[: index + 1].strip() if index != -1 else s.strip()

                    # 放映回数やサブタイトルを取得する
                    episode_str = ""
                    try:
                        title_elem = target.find_element(By.CSS_SELECTOR, "h2.title")
                        title_text = title_elem.text
                        m = re.search(r"\(\d+\)", title_text)
                        if m:
                            episode_str = m.group(0)
                        else:
                            parts = re.split(r"[ 　]", title_text, 1)
                            if len(parts) > 1:
                                episode_str = parts[1].replace(" ", "_").replace("　", "_")
                    except Exception:
                        pass

                    fname = f"{name}_{date_str}_{episode_str}" if episode_str else f"{name}_{date_str}"
                    out_path = dl._sanitize_filename(os.path.join(output_dir, fname + ".mp3"))
                    out_basename = os.path.basename(out_path)

                    local_exists = os.path.exists(out_path) and os.path.getsize(out_path) >= min_size_bytes
                    remote_exists = gdrive_upload and (out_basename in remote_existing)

                    if skip_existing and (remote_exists or (local_exists and not gdrive_upload)):
                        logger.info(f"スキップ（取得済み）: {out_basename}")
                        skipped += 1
                        continue

                    if not local_exists or args.force:
                        target2 = target.find_element(By.CSS_SELECTOR, "div.nol_audio_player_base")
                        target_url = target2.get_attribute("data-hlsurl")

                        if target_url:
                            logger.info(f"ダウンロード中: {out_basename}")
                            dl.dlm3u8(target_url, out_path)
                            downloaded += 1
                        else:
                            logger.warning(f"音声URLが取得できませんでした: {fname}")
                            failed += 1
                            continue

                    if gdrive_upload and drive_service is not None and (not remote_exists or args.force):
                        import gdrive_uploader

                        logger.info(f"Google Drive へアップロード中: {out_basename}")
                        gdrive_uploader.upload_file(drive_service, out_path, gdrive_folder_id)
                        remote_existing.add(out_basename)
                        uploaded += 1

                        if delete_local_after_upload and os.path.exists(out_path):
                            os.remove(out_path)
                            logger.info(f"ローカル一時ファイルを削除: {out_basename}")
                except Exception as e:
                    logger.error(f"処理中にエラーが発生しました: {e}")
                    failed += 1
    finally:
        driver.quit()

    summary = f"新規DL: {downloaded}件 / Drive UP: {uploaded}件 / スキップ: {skipped}件 / 失敗: {failed}件"
    logger.info(f"完了 | {summary}")
    notify_title = "NHKラジオ取得が完了しました" if failed == 0 else "NHKラジオ取得（一部エラー）"
    notify_windows(notify_title, summary)


if __name__ == "__main__":
    main()
