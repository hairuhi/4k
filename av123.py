"""123AV page/player adapter. Browser scripts run in an isolated browser profile."""
import base64
import html
import http.cookiejar
import re
import time
from urllib.parse import urljoin, urlparse

from curl_cffi import requests
from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import DownloadCancelled, ExtractorError


WATCH_KEY = b"QgYgkSJJnpAAWy31"


def decode_watch_url(value):
    value = html.unescape(value or "").strip()
    if not value.startswith(("https://", "http://", "//")):
        raw = base64.b64decode(value, validate=True)
        value = bytes(byte ^ WATCH_KEY[i % len(WATCH_KEY)] for i, byte in enumerate(raw)).decode("utf-8")
    if value.startswith("//"):
        value = "https:" + value
    if urlparse(value).scheme not in ("http", "https") or not urlparse(value).hostname:
        raise ValueError("Invalid player URL")
    return value


def page_metadata(document, fallback_id):
    movie = re.search(r'\bMovie\s*\(\s*\{\s*[\"\']?id[\"\']?\s*:\s*[\"\']?(\d+)', document)
    title = re.search(r'<h1\b[^>]*>(.*?)</h1>', document, re.I | re.S)
    if not title:
        title = re.search(r'<title\b[^>]*>(.*?)</title>', document, re.I | re.S)
    text = html.unescape(re.sub(r'<[^>]+>', '', title.group(1))) if title else ''
    text = re.sub(r'\s+', ' ', text).strip()
    text = re.sub(r'\s*\|\s*123AV.*$', '', text, flags=re.I)
    return {'id': movie.group(1) if movie else fallback_id, 'title': text or fallback_id,
            'movie_id': movie.group(1) if movie else None}


def playlist_info(text, base_url):
    """m3u8 내용 → (전체 길이(초), 하위 재생목록 주소). 화질 목록이면 길이는 0 이다."""
    lines = [line.strip() for line in (text or '').splitlines()]
    if any(line.startswith('#EXT-X-STREAM-INF') for line in lines):
        after = False
        for line in lines:
            if line.startswith('#EXT-X-STREAM-INF'):
                after = True
            elif after and line and not line.startswith('#'):
                return 0.0, urljoin(base_url, line)
        return 0.0, None
    return sum(float(n) for n in re.findall(r'#EXTINF:\s*([\d.]+)', text or '')), None


class AV123IE(InfoExtractor):
    IE_NAME = "123av"
    _VALID_URL = r'https?://(?:[\w-]+\.)?123av\.com/(?P<id>[^?#]+)'

    # 플레이어는 본편보다 광고나 미리보기 클립을 먼저 부르기도 한다. 이보다 짧은 것은 본편으로 보지 않는다.
    _MIN_DURATION = 180

    def __init__(self, downloader=None, cancel_event=None):
        super().__init__(downloader)
        self.cancel_event = cancel_event

    def _check_cancel(self):
        if self.cancel_event and self.cancel_event.is_set():
            raise DownloadCancelled("DOWNLOAD_CANCELLED_BY_USER")

    def _stream_duration(self, context, response, headers):
        """잡힌 재생목록의 길이(초). 읽을 수 없으면 None."""
        from playwright.sync_api import Error as BrowserError

        try:
            try:
                text = response.text()
            except BrowserError:
                text = context.request.get(response.url, headers=headers, timeout=15000).text()
            duration, variant = playlist_info(text, response.url)
            if variant:
                reply = context.request.get(variant, headers=headers, timeout=15000)
                if not reply.ok:
                    return None
                duration, _ = playlist_info(reply.text(), variant)
            return duration
        except (BrowserError, UnicodeError, ValueError):
            return None

    def _browser_stream(self, targets):
        from playwright.sync_api import sync_playwright, Error as BrowserError

        with sync_playwright() as playwright:
            browser = None
            # Use installed browsers, with a fresh temporary profile (never a personal profile).
            for channel in ("msedge", "chrome"):
                self._check_cancel()
                try:
                    browser = playwright.chromium.launch(channel=channel, headless=True)
                    break
                except BrowserError:
                    continue
            if browser is None:
                raise ExtractorError("123AV player requires Microsoft Edge or Google Chrome to be installed.", expected=True)
            skipped = []
            try:
                context = browser.new_context()
                cookies = []
                for cookie in self._downloader.cookiejar:
                    item = {'name': cookie.name, 'value': cookie.value, 'domain': cookie.domain,
                            'path': cookie.path or '/', 'secure': cookie.secure}
                    if cookie.expires and cookie.expires > time.time():
                        item['expires'] = cookie.expires
                    elif cookie.expires:
                        continue
                    cookies.append(item)
                if cookies:
                    context.add_cookies(cookies)
                for target, referer in targets:
                    self._check_cancel()
                    found = []
                    page = context.new_page()

                    def on_response(response):
                        path = urlparse(response.url).path.lower()
                        if response.ok and path.endswith('.m3u8'):
                            request_headers = response.request.all_headers()
                            headers = {k: v for k, v in request_headers.items()
                                       if k.lower() in ('referer', 'origin', 'user-agent')}
                            found.append((response, headers))

                    def route_request(route):
                        path = urlparse(route.request.url).path.lower()
                        if route.request.resource_type in ('image', 'font', 'media') or path.endswith(('.ts', '.m4s')):
                            route.abort()
                        else:
                            route.continue_()

                    page.route('**/*', route_request)
                    page.on('response', on_response)
                    try:
                        try:
                            page.goto(target, referer=referer, wait_until='domcontentloaded', timeout=30000)
                        except BrowserError:
                            if not found:
                                continue
                        deadline = time.monotonic() + 20
                        stream, checked = None, 0
                        while time.monotonic() < deadline:
                            self._check_cancel()
                            while checked < len(found) and not stream:
                                response, headers = found[checked]
                                checked += 1
                                duration = self._stream_duration(context, response, headers)
                                if duration is not None and duration >= self._MIN_DURATION:
                                    stream = response.url, headers
                                else:
                                    length = '?' if duration is None else round(duration)
                                    skipped.append(f'{urlparse(response.url).hostname} {length}s')
                            if stream:
                                break
                            # Some HTML5 players wait for an explicit play request.
                            for frame in page.frames:
                                try:
                                    frame.evaluate("document.querySelectorAll('video').forEach(v => {v.muted=true; v.play().catch(()=>{});})")
                                except BrowserError:
                                    pass
                            page.wait_for_timeout(250)
                        if stream:
                            # Carry the temporary player's session to yt-dlp, never into persistent browser storage.
                            for item in context.cookies():
                                self._downloader.cookiejar.set_cookie(http.cookiejar.Cookie(
                                    0, item['name'], item['value'], None, False, item['domain'], True,
                                    item['domain'].startswith('.'), item['path'], True, item['secure'],
                                    int(item['expires']) if item.get('expires', -1) > 0 else None,
                                    False, None, None, {}))
                            return stream
                    finally:
                        page.close()
            finally:
                browser.close()
        if skipped:
            raise ExtractorError(
                f"123AV: 본편을 찾지 못했습니다. 광고나 미리보기로 보이는 짧은 영상만 있어 받지 않았습니다. "
                f"(페이지 {len(targets)}개 확인, {', '.join(skipped[:6])})", expected=True)
        raise ExtractorError(
            "123AV: Could not find a playable stream. The player may have changed, or the page requires a session. "
            "Check playback in your browser and, if needed, select a cookies.txt file.", expected=True)

    def _real_extract(self, url):
        self._check_cancel()
        video_id = self._match_id(url).rstrip('/').split('/')[-1]
        targets = []
        metadata = {'id': video_id, 'title': video_id}
        with requests.Session(impersonate='chrome') as session:
            for cookie in self._downloader.cookiejar:
                session.cookies.set(cookie.name, cookie.value, domain=cookie.domain, path=cookie.path)
            page = session.get(url, timeout=30)
            if page.status_code == 200:
                metadata = page_metadata(page.text, video_id)
                if metadata.get('movie_id'):
                    parsed = urlparse(page.url)
                    locale = re.match(r'^/([a-z]{2})(?:/|$)', parsed.path)
                    locale = locale.group(1) if locale else 'en'
                    ajax_url = f'{parsed.scheme}://{parsed.netloc}/{locale}/ajax/v/{metadata["movie_id"]}/videos'
                    self._check_cancel()
                    response = session.get(ajax_url, headers={'Referer': page.url, 'X-Requested-With': 'XMLHttpRequest'}, timeout=30)
                    if response.status_code == 200:
                        try:
                            payload = response.json()
                            items = (payload.get('result') or {}).get('watch') or []
                            for item in items:
                                try:
                                    targets.append((decode_watch_url(item.get('url')), page.url))
                                except (ValueError, UnicodeError, AttributeError):
                                    continue
                        except (ValueError, AttributeError):
                            pass
                # Directly embedded players are also supported if the AJAX layout changes.
                for frame in re.findall(r'<iframe\b[^>]*\bsrc=[\"\']([^\"\']+)', page.text, re.I):
                    candidate = urljoin(page.url, html.unescape(frame))
                    if urlparse(candidate).scheme in ('http', 'https'):
                        targets.append((candidate, page.url))
            elif page.status_code not in (403, 503):
                raise ExtractorError(f'123AV page returned HTTP {page.status_code}', expected=True)
            for cookie in session.cookies.jar:
                self._downloader.cookiejar.set_cookie(cookie)
        # The page itself is a fallback for client-rendered players and temporary session checks.
        targets.append((url, None))
        targets = list(dict.fromkeys(targets))[:5]
        stream, headers = self._browser_stream(targets)
        self._check_cancel()
        formats, subtitles = self._extract_m3u8_formats_and_subtitles(
            stream, metadata['id'], ext='mp4', headers=headers)
        return {'id': metadata['id'], 'title': metadata['title'], 'webpage_url': url,
                'formats': formats, 'subtitles': subtitles, 'http_headers': headers}
