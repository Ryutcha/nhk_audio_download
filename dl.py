import os
import re
import time
import requests
import urllib.parse as up
import sys
import yt_dlp

def _dlm3u8(url,session=None,log=sys.stdout):
        if not session:
                session=requests.Session()
        resdata=bytes()
        res=session.get(url)
        for line in res.text.split("\n"):
                if not line:    #skip empty
                        continue
                if line[0]=="#":    #skip comment
                        continue
                vurl=up.urljoin(url,line)
                if log:
                        print("vurl",vurl,file=log)
                if ".m3u8" in vurl:    #dl m3u8
                        resdata+=_dlm3u8(vurl,session=session)
                elif ".ts" in vurl:    #dl ts
                        res=session.get(vurl)
                        resdata+=res.content
        return resdata

def _sanitize_filename(fname):
        # Windows でファイル名に使えない文字を置換する
        directory, base = os.path.split(fname)
        safe_base = re.sub(r'[\\/:*?"<>|]', '_', base)
        return os.path.join(directory, safe_base) if directory else safe_base

def dlm3u8(url, fname, max_attempts=3):
        """yt-dlp のネイティブ HLS ダウンローダーで音声を取得し MP3 に変換する。"""
        safe_fname = _sanitize_filename(fname)
        base_name, _ = os.path.splitext(safe_fname)
        escaped_base = base_name.replace('%', '%%')

        ydl_opts = {
                'format': 'bestaudio/best',
                'outtmpl': f'{escaped_base}.%(ext)s',
                'hls_prefer_native': True,
                'fixup': 'never',
                'retries': 10,
                'fragment_retries': 10,
                'file_access_retries': 5,
                'skip_unavailable_fragments': False,
                'overwrites': True,
                'postprocessors': [{
                        'key': 'FFmpegExtractAudio',
                        'preferredcodec': 'mp3',
                        'preferredquality': '128',
                }],
        }

        for attempt in range(1, max_attempts + 1):
                try:
                        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                                ydl.download([url])
                        return
                except Exception as e:
                        print(f"ダウンロード失敗 ({attempt}/{max_attempts}): {safe_fname} - {e}")
                        if attempt < max_attempts:
                                time.sleep(3)
                        else:
                                raise
