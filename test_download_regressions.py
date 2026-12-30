import base64
import threading
import unittest
from unittest.mock import patch, MagicMock

import yt_dlp
from av123 import AV123IE, WATCH_KEY, decode_watch_url, page_metadata, playlist_info
from core import DownloaderCore


class DownloadRegressions(unittest.TestCase):
    def test_obfuscated_player_url_keeps_query(self):
        value = 'https://player.example/embed/test?token=abc&quality=auto'
        raw = value.encode()
        encoded = base64.b64encode(bytes(b ^ WATCH_KEY[i % len(WATCH_KEY)] for i, b in enumerate(raw))).decode()
        self.assertEqual(decode_watch_url(encoded), value)

    def test_direct_url_and_html_entities(self):
        self.assertEqual(decode_watch_url('//player.example/test?a=1&amp;b=2'), 'https://player.example/test?a=1&b=2')

    def test_invalid_player_url(self):
        for value in ('javascript:alert(1)', '', 'not base64', base64.b64encode(b'bad').decode()):
            with self.assertRaises((ValueError, UnicodeError)):
                decode_watch_url(value)

    def test_flexible_page_metadata(self):
        data = page_metadata('<h1 class="title">Sample &amp; <b>video</b> | 123AV</h1> Movie( { "id" : 42, x:1})', 'fallback')
        self.assertEqual(data['id'], '42')
        self.assertEqual(data['title'], 'Sample & video')

    def test_title_falls_back_to_id(self):
        self.assertEqual(page_metadata('', '123')['title'], '123')

    def test_playlist_duration_and_variant(self):
        clip = '#EXTM3U\n#EXTINF:6.5,\na.ts\n#EXTINF:4,\nb.ts\n#EXT-X-ENDLIST'
        self.assertEqual(playlist_info(clip, 'https://a.example/x.m3u8'), (10.5, None))
        master = '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\n\nlow/index.m3u8\n'
        self.assertEqual(playlist_info(master, 'https://a.example/v/x.m3u8'), (0.0, 'https://a.example/v/low/index.m3u8'))

    def test_real_host_matching(self):
        core = DownloaderCore()
        self.assertTrue(core._is_youtube_url('https://www.youtube.com/watch?v=test'))
        self.assertFalse(core._is_youtube_url('https://youtube.com.example/watch'))
        self.assertFalse(core._is_youtube_url('https://example.com/?url=youtube.com'))
        self.assertTrue(AV123IE.suitable('https://123av.com/ko/v/sample'))
        self.assertFalse(AV123IE.suitable('https://123av.com.example/ko/v/sample'))

    def test_adapter_registered_before_generic(self):
        with DownloaderCore()._create_ydl({'quiet': True}) as ydl:
            names = list(ydl._ies)
            self.assertLess(names.index('AV123'), names.index('Generic'))

    def test_cancel_before_network(self):
        event = threading.Event()
        event.set()
        with patch.object(DownloaderCore, '_create_ydl') as create:
            result = DownloaderCore().download('https://example.com/video.mp4', {}, cancel_event=event)
        self.assertTrue(result['cancelled'])
        create.assert_not_called()

    def test_format_error_is_not_reported_as_login(self):
        with patch.object(DownloaderCore, '_create_ydl') as create:
            create.return_value.__enter__.return_value.extract_info.side_effect = yt_dlp.utils.DownloadError('Requested format is not available')
            result = DownloaderCore().download('https://www.youtube.com/watch?v=test', {})
        self.assertFalse(result['success'])
        self.assertIn('quality or format', result['error'])

    def test_403_preserves_original_and_does_not_try_unselected_browsers(self):
        with patch.object(DownloaderCore, '_create_ydl') as create:
            create.return_value.__enter__.return_value.extract_info.side_effect = yt_dlp.utils.DownloadError('HTTP Error 403: Forbidden')
            result = DownloaderCore().download('https://www.youtube.com/watch?v=test', {})
        self.assertEqual(create.call_count, 1)
        self.assertIn('403', result['error'])
        self.assertNotIn('cookiesfrombrowser', create.call_args.args[0])
        self.assertNotIn('extractor_args', create.call_args.args[0])

    def test_no_info_is_not_success(self):
        with patch.object(DownloaderCore, '_create_ydl') as create:
            create.return_value.__enter__.return_value.extract_info.return_value = None
            result = DownloaderCore().download('https://example.com/video.mp4', {})
        self.assertFalse(result['success'])

    def test_channel_auth_is_forwarded(self):
        with patch.object(DownloaderCore, '_create_ydl') as create:
            create.return_value.__enter__.return_value.extract_info.return_value = {'entries': []}
            DownloaderCore().get_channel_videos('https://youtube.com/@example', options={'cookies_browser': 'edge'})
        self.assertEqual(create.call_args.args[0]['cookiesfrombrowser'], ('edge',))

    def test_windows_safe_and_trimmed_filenames(self):
        with patch.object(DownloaderCore, '_create_ydl') as create:
            create.return_value.__enter__.return_value.extract_info.return_value = {'title': 'x' * 300}
            result = DownloaderCore().download('https://example.com/video.mp4', {})
        self.assertTrue(result['success'])
        opts = create.call_args.args[0]
        self.assertTrue(opts.get('windowsfilenames'))
        self.assertLessEqual(opts.get('trim_file_name', 999), 150)


if __name__ == '__main__':
    unittest.main()
