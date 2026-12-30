"""Offline end-to-end checks; --youtube also downloads a short public test video."""
import base64
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import importlib.metadata
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import traceback

import yt_dlp
from av123 import AV123IE, WATCH_KEY
from app_paths import get_app_dir, get_data_dir
from core import DownloaderCore


class FixtureIE(AV123IE):
    _VALID_URL = r'http://127\.0\.0\.1:\d+/en/v/(?P<id>fixture)'
    IE_NAME = 'fixture-player'
    _MIN_DURATION = 3


class FixtureCore(DownloaderCore):
    def _create_ydl(self, options, cancel_event=None):
        ydl = yt_dlp.YoutubeDL(options, auto_init=False)
        ydl.add_info_extractor(FixtureIE(ydl, cancel_event))
        ydl.add_default_info_extractors()
        return ydl


def run():
    report = {'checks': {}, 'success': False}
    output = Path(get_data_dir()) / 'diagnostics' / 'download_self_test.json'
    if '--report' in sys.argv:
        output = Path(sys.argv[sys.argv.index('--report') + 1])
    output.parent.mkdir(parents=True, exist_ok=True)
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0
    try:
        app_dir = Path(get_app_dir())
        if not (app_dir / 'ffmpeg.exe').exists():
            app_dir = app_dir.parent / 'dist' / 'Py4KDownloaderWindows'
        ffmpeg, ffprobe = app_dir / 'ffmpeg.exe', app_dir / 'ffprobe.exe'
        core = DownloaderCore()
        report['runtime'] = core.ydl_opts['js_runtimes']
        report['yt_dlp'] = yt_dlp.version.__version__
        report['ejs'] = importlib.metadata.version('yt-dlp-ejs')
        for name, runtime in report['runtime'].items():
            result = subprocess.check_output([runtime['path'], '--version'], creationflags=flags, text=True)
            report['checks'][name] = result.strip()
        assert report['runtime'], 'Missing JavaScript runtime'

        with tempfile.TemporaryDirectory(prefix='py4k-download-check-') as tmp:
            root = Path(tmp)
            subprocess.run([str(ffmpeg), '-hide_banner', '-loglevel', 'error', '-y',
                            '-f', 'lavfi', '-i', 'testsrc=size=160x90:rate=10',
                            '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=44100',
                            '-t', '5', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac',
                            str(root / 'source.mp4')], check=True, capture_output=True, creationflags=flags)
            subprocess.run([str(ffmpeg), '-hide_banner', '-loglevel', 'error', '-y',
                            '-i', str(root / 'source.mp4'), '-c', 'copy', '-hls_time', '1',
                            '-hls_list_size', '0', str(root / 'stream.m3u8')],
                           check=True, capture_output=True, creationflags=flags)

            # 본편보다 먼저 불리는 1초짜리 광고
            subprocess.run([str(ffmpeg), '-hide_banner', '-loglevel', 'error', '-y', '-t', '1',
                            '-i', str(root / 'source.mp4'), '-c', 'copy', '-hls_list_size', '0', str(root / 'ad.m3u8')],
                           check=True, capture_output=True, creationflags=flags)
            (root / 'master.m3u8').write_text('#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=200000,RESOLUTION=160x90\nstream.m3u8\n')

            class Handler(SimpleHTTPRequestHandler):
                def log_message(self, *args):
                    pass

                def do_GET(self):
                    base = f'http://127.0.0.1:{self.server.server_port}'
                    content, content_type = None, 'text/html'
                    if self.path == '/en/v/fixture':
                        content = '<h1>Fixture video</h1><script>Movie({id: 42,});</script>'
                    elif self.path == '/en/ajax/v/42/videos':
                        raw = (base + '/player').encode()
                        encoded = base64.b64encode(bytes(b ^ WATCH_KEY[i % len(WATCH_KEY)] for i, b in enumerate(raw))).decode()
                        content = json.dumps({'result': {'watch': [{'url': encoded}]}})
                        content_type = 'application/json'
                    elif self.path == '/player':
                        content = '<html><script>fetch("/ad.m3u8").then(() => setTimeout(() => fetch("/master.m3u8"), 1500))</script></html>'
                    elif self.path.endswith(('.m3u8', '.ts')):
                        if 'player_session=fixture' not in self.headers.get('Cookie', '') or not self.headers.get('Referer', '').startswith(base):
                            self.send_error(403, 'Missing player headers/session')
                            return
                    if content is None:
                        return super().do_GET()
                    data = content.encode()
                    self.send_response(200)
                    self.send_header('Content-Type', content_type)
                    self.send_header('Content-Length', str(len(data)))
                    if self.path == '/player':
                        self.send_header('Set-Cookie', 'player_session=fixture; Path=/; SameSite=Lax')
                    self.end_headers()
                    self.wfile.write(data)

            server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=tmp))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = f'http://127.0.0.1:{server.server_port}'
                for name, downloader, url, mode in (
                    ('direct_video', core, base + '/source.mp4', 'video'),
                    ('audio_conversion', core, base + '/source.mp4', 'audio'),
                    ('player_ajax_hls_cookies', FixtureCore(), base + '/en/v/fixture', 'video'),
                ):
                    folder = root / name
                    result = downloader.download(url, {'save_path': str(folder), 'type': mode, 'resolution': '720'})
                    assert result['success'], result.get('error')
                    files = [p for p in folder.iterdir() if p.suffix in ('.mp4', '.mp3')]
                    assert files, f'{name}: no output media'
                    probe = subprocess.check_output([str(ffprobe), '-v', 'error', '-show_entries', 'stream=codec_type:format=duration',
                                                     '-of', 'json', str(files[0])], creationflags=flags)
                    media = json.loads(probe)
                    types = [s['codec_type'] for s in media['streams']]
                    assert float(media['format']['duration']) > 4, f'{name}: wrong or truncated media'
                    assert 'audio' in types and (mode == 'audio' or 'video' in types), types
                    report['checks'][name] = {'passed': True, 'streams': types, 'bytes': files[0].stat().st_size}
                cancelled = threading.Event()
                cancelled.set()
                result = core.download(base + '/source.mp4', {}, cancel_event=cancelled)
                assert result.get('cancelled') and not result['success']
                report['checks']['cancellation'] = True

                if '--youtube' in sys.argv:
                    folder = root / 'youtube'
                    result = core.download('https://www.youtube.com/watch?v=jNQXAC9IVRw',
                                           {'save_path': str(folder), 'resolution': '360', 'type': 'video'})
                    assert result['success'], result.get('error')
                    files = [p for p in folder.iterdir() if p.suffix in ('.mp4', '.webm', '.mkv')]
                    assert files, 'YouTube returned no output file'
                    probe = subprocess.check_output([str(ffprobe), '-v', 'error', '-show_entries', 'stream=codec_type',
                                                     '-of', 'json', str(files[0])], creationflags=flags)
                    types = [s['codec_type'] for s in json.loads(probe)['streams']]
                    assert 'audio' in types and 'video' in types, types
                    report['checks']['youtube_public_video'] = {'passed': True, 'streams': types, 'bytes': files[0].stat().st_size}
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)
        report['success'] = True
    except Exception:
        report['error'] = traceback.format_exc()
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    if sys.stdout:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['success'] else 1


if __name__ == '__main__':
    sys.exit(run())
