import os
import re
import shutil
import sys
from urllib.parse import urlparse

import yt_dlp
from curl_cffi import requests as cffi_requests
from app_paths import get_app_dir, get_default_download_dir
from av123 import AV123IE


class DownloaderCore:
    def __init__(self):
        self.ydl_opts = {
            "quiet": True,
            "noprogress": True,
            "socket_timeout": 30,
            "js_runtimes": self._js_runtimes(),
        }

    def _js_runtimes(self):
        runtimes = {}
        for name in ("deno", "node"):
            filename = name + (".exe" if sys.platform == "win32" else "")
            candidates = (os.path.join(get_app_dir(), filename),
                          os.path.join(os.path.dirname(get_app_dir()), "runtime", filename),
                          shutil.which(name))
            path = next((p for p in candidates if p and os.path.isfile(p)), None)
            if path:
                runtimes[name] = {"path": path}
        return runtimes

    def _create_ydl(self, options, cancel_event=None):
        # Register the missing site adapter before GenericIE catches the URL.
        ydl = yt_dlp.YoutubeDL(options, auto_init=False)
        ydl.add_info_extractor(AV123IE(ydl, cancel_event))
        ydl.add_default_info_extractors()
        return ydl

    def _is_youtube_url(self, url):
        host = (urlparse(url or "").hostname or "").lower()
        return any(host == domain or host.endswith("." + domain)
                   for domain in ("youtube.com", "youtu.be", "youtube-nocookie.com"))

    def get_info(self, url):
        """
        Extract metadata without downloading.
        """
        info_opts = dict(self.ydl_opts)
        if "supjav.com" in url:
            resolved_url = self._resolve_supjav_url(url)
            if resolved_url:
                print(f"Resolving Supjav to: {resolved_url}")
                url = resolved_url
                info_opts["http_headers"] = {"Referer": "https://supjav.com/"}
            else:
                print("Failed to resolve Supjav URL")

        try:
            with self._create_ydl(info_opts) as ydl:
                return ydl.extract_info(url, download=False)
        except Exception as e:
            print(f"Error fetching info: {e}")
            return None

    def _resolve_supjav_url(self, url):
        try:
            page_resp = cffi_requests.get(
                url,
                impersonate="chrome",
                headers={"Referer": "https://supjav.com/"},
            )
            if page_resp.status_code != 200:
                print(f"Supjav page fetch failed: {page_resp.status_code}")
                return None

            servers = {}
            for match in re.finditer(r'data-link="([^"]+)">([^<]+)</a>', page_resp.text):
                token = match.group(1)
                name = match.group(2).strip()
                servers[name] = token

            for server_name in ["ST", "DS", "JPA"]:
                if server_name not in servers:
                    continue

                print(f"Attempting to resolve video using server: {server_name}")
                target_token = servers[server_name]
                api_url = f"https://lk1.supremejav.com/supjav.php?c={target_token[::-1]}"

                try:
                    api_resp = cffi_requests.get(
                        api_url,
                        impersonate="chrome",
                        headers={"Referer": "https://supjav.com/"},
                        allow_redirects=False,
                    )
                    if api_resp.status_code not in [301, 302]:
                        continue

                    final_url = api_resp.headers.get("Location")
                    if not final_url:
                        continue

                    if "streamtape" in final_url and "/e/" in final_url:
                        try:
                            print(f"Manually extracting from StreamTape: {final_url}")
                            streamtape_resp = cffi_requests.get(
                                final_url,
                                impersonate="chrome",
                                headers={"Referer": "https://supjav.com/"},
                            )
                            if streamtape_resp.status_code == 200:
                                id_match = re.search(
                                    r"var\s+srclink\s*=\s*\$\('#([^']+)'\)\.text",
                                    streamtape_resp.text,
                                )
                                target_id = id_match.group(1) if id_match else "botlink"
                                assign_regex = (
                                    r"document\.getElementById\('"
                                    + re.escape(target_id)
                                    + r"'\)\.innerHTML\s*=\s*'([^']*)'\s*\+\s*"
                                    + r"(?:''\s*\+\s*)?\('([^']*)'\)\.substring\((\d+)\)"
                                    + r"(?:\.substring\((\d+)\))?"
                                )
                                assign_match = re.search(assign_regex, streamtape_resp.text)
                                if assign_match:
                                    part1 = assign_match.group(1)
                                    part2 = assign_match.group(2)
                                    offset1 = int(assign_match.group(3))
                                    decoded_part2 = part2[offset1:]
                                    if assign_match.group(4):
                                        offset2 = int(assign_match.group(4))
                                        decoded_part2 = decoded_part2[offset2:]
                                    direct_url = part1 + decoded_part2
                                    if direct_url.startswith("//"):
                                        direct_url = "https:" + direct_url
                                    if "&stream=1" not in direct_url:
                                        direct_url += "&stream=1"
                                    print(f"Extracted direct StreamTape URL: {direct_url}")
                                    return direct_url
                        except Exception as e:
                            print(f"StreamTape manual extraction failed: {e}")

                    check_resp = cffi_requests.head(
                        final_url,
                        impersonate="chrome",
                        headers={"Referer": "https://supjav.com/"},
                        timeout=5,
                        verify=False,
                    )
                    if check_resp.status_code == 404:
                        print(f"Server {server_name} returned 404. Video likely deleted.")
                        continue
                    if check_resp.status_code in [200, 302]:
                        print(f"Server {server_name} seems valid.")
                        return final_url

                    print(f"Server {server_name} returned status {check_resp.status_code}. Using it anyway.")
                    return final_url
                except Exception as e:
                    print(f"Error resolving {server_name}: {e}")

            print("All server attempts failed.")
            return None
        except Exception as e:
            print(f"Supjav resolution error: {e}")
            return None

    def get_channel_videos(self, url, start=1, end=10, options=None):
        """
        Extract flat playlist entries for batch downloads.
        """
        opts = {**self.ydl_opts,
            "quiet": True,
            "extract_flat": True,
            "playliststart": start,
            "playlistend": end,
        }
        options = options or {}
        if options.get("cookie_file"):
            opts["cookiefile"] = options["cookie_file"]
        elif options.get("cookies_browser"):
            opts["cookiesfrombrowser"] = (options["cookies_browser"],)
        try:
            with self._create_ydl(opts) as ydl:
                result = ydl.extract_info(url, download=False)
                if "entries" in result:
                    return result["entries"]
                return []
        except Exception as e:
            print(f"Error fetching channel videos: {e}")
            return []

    def download(self, url, options, progress_callback=None, logger=None, cancel_event=None):
        """
        Download a single media item using yt-dlp.
        """
        save_path = options.get("save_path") or get_default_download_dir()
        try:
            os.makedirs(save_path, exist_ok=True)
        except OSError:
            pass
        is_youtube = self._is_youtube_url(url)
        if cancel_event and cancel_event.is_set():
            return {"success": False, "cancelled": True, "error": "Download cancelled by user."}

        def _progress_hook(d):
            if cancel_event and cancel_event.is_set():
                raise yt_dlp.utils.DownloadCancelled("DOWNLOAD_CANCELLED_BY_USER")
            if progress_callback:
                progress_callback(d)

        ydl_opts = {
            **self.ydl_opts,
            "paths": {"home": save_path},
            "outtmpl": "%(title)s.%(ext)s",
            "windowsfilenames": True,
            "trim_file_name": 100,
            "progress_hooks": [_progress_hook],
            "quiet": True,
            "retries": 10,
            "fragment_retries": 10,
            "extractor_retries": 3,
        }

        if is_youtube:
            # yt-dlp chooses current supported clients and the installed EJS solver.
            ydl_opts["noplaylist"] = True

        if "supjav.com" in url:
            resolved_url = self._resolve_supjav_url(url)
            if resolved_url:
                url = resolved_url
                if logger:
                    logger.info(f"Resolved Supjav URL to: {url}")
                ydl_opts.setdefault("http_headers", {})
                ydl_opts["http_headers"]["Referer"] = "https://supjav.com/"
            else:
                return {
                    "success": False,
                    "error": (
                        "Could not resolve the Supjav link to a real video URL.\n"
                        "This may be a site session check or server response issue, not necessarily a login problem.\n"
                        "Please try again later."
                    ),
                }
        elif "onlyfans.com" in url:
            if logger:
                logger.info("Detected OnlyFans URL. Ensuring cookies are used.")
            if not options.get("cookie_file") and not options.get("cookies_browser"):
                if logger:
                    logger.warning("OnlyFans requires authentication. Please use cookies.txt or browser cookies.")
        elif "xfans.com" in url or "xfans" in url:
            if logger:
                logger.info("Detected XFans URL.")
            ydl_opts.setdefault("http_headers", {})
            ydl_opts["http_headers"]["Referer"] = url

        ffmpeg_search_dirs = []
        if getattr(sys, "frozen", False):
            ffmpeg_search_dirs.append(os.path.dirname(sys.executable))
            ffmpeg_search_dirs.append(os.getcwd())
            ffmpeg_search_dirs.append(getattr(sys, "_MEIPASS", ""))
        else:
            current_dir = os.path.dirname(os.path.abspath(__file__))
            parent_dir = os.path.dirname(current_dir)
            ffmpeg_search_dirs.append(current_dir)
            ffmpeg_search_dirs.append(parent_dir)
            ffmpeg_search_dirs.append(os.path.join(parent_dir, "dist", "Py4KDownloaderWindows"))
            ffmpeg_search_dirs.append(os.getcwd())

        ffmpeg_found_dir = None
        for search_dir in ffmpeg_search_dirs:
            if not search_dir:
                continue
            for binary_name in ("ffmpeg", "ffmpeg.exe"):
                if os.path.exists(os.path.join(search_dir, binary_name)):
                    ffmpeg_found_dir = search_dir
                    break
            if ffmpeg_found_dir:
                break

        system_ffmpeg = shutil.which("ffmpeg")
        if ffmpeg_found_dir:
            ydl_opts["ffmpeg_location"] = ffmpeg_found_dir
            if logger:
                logger.info(f"FFmpeg found at: {ffmpeg_found_dir}")
        elif system_ffmpeg:
            ydl_opts["ffmpeg_location"] = os.path.dirname(system_ffmpeg)
            if logger:
                logger.info(f"FFmpeg found in PATH: {system_ffmpeg}")
        elif logger:
            searched = ", ".join(ffmpeg_search_dirs)
            logger.warning(f"FFmpeg not found in: [{searched}]. Using system PATH.")

        if logger:
            ydl_opts["logger"] = logger

        if options.get("cookie_file"):
            ydl_opts["cookiefile"] = options.get("cookie_file")
        elif options.get("cookies_browser"):
            browser_name = str(options.get("cookies_browser") or "chrome").strip().lower()
            ydl_opts["cookiesfrombrowser"] = (browser_name,)

        if options.get("type") == "audio":
            ydl_opts.update(
                {
                    "format": "bestaudio/best",
                    "postprocessors": [
                        {
                            "key": "FFmpegExtractAudio",
                            "preferredcodec": "mp3",
                            "preferredquality": "192",
                        }
                    ],
                }
            )
        else:
            res = options.get("resolution")
            if res:
                if is_youtube:
                    ydl_opts["format"] = f"bv*[height<=?{res}]+ba/b[height<=?{res}]"
                else:
                    ydl_opts["format"] = f"bv*[height<=?{res}]+ba/b[height<=?{res}]"
            else:
                ydl_opts["format"] = "bv*+ba/b" if is_youtube else "bestvideo+bestaudio/best"
            ydl_opts["merge_output_format"] = "mp4"

        if options.get("subtitles"):
            ydl_opts.update(
                {
                    "writesubtitles": True,
                    "writeautomaticsub": True,
                    "subtitleslangs": ["ko", "en"],
                    "embedsubtitles": True,
                }
            )

        def run_with_opts(run_opts):
            with self._create_ydl(run_opts, cancel_event) as ydl:
                return ydl.extract_info(url, download=True)

        try:
            info = run_with_opts(ydl_opts)
            if info is None:
                raise RuntimeError("No downloadable media was returned.")
            return {"success": True, "info": info}
        except Exception as e:
            original_error = str(e)
            lower_error = original_error.lower()
            retry_note = ""

            # If explicit browser cookies fail due DB lock, fallback once without cookies.
            if (
                is_youtube
                and options.get("cookies_browser")
                and "could not copy" in lower_error
                and "cookie database" in lower_error
            ):
                retry_opts = dict(ydl_opts)
                retry_opts.pop("cookiesfrombrowser", None)
                try:
                    info = run_with_opts(retry_opts)
                    return {"success": True, "info": info}
                except Exception as retry_exc:
                    original_error = str(retry_exc)
                    lower_error = original_error.lower()
                    retry_note = "Retried without browser cookies, but it still failed."

            if (cancel_event and cancel_event.is_set()) or isinstance(e, yt_dlp.utils.DownloadCancelled) or "download_cancelled_by_user" in lower_error:
                return {"success": False, "cancelled": True, "error": "Download cancelled by user."}
            if "unsupported url" in lower_error:
                error_msg = (
                    "Unsupported URL.\n"
                    "This site cannot be downloaded directly with the default yt-dlp extractor, or it needs site-specific extraction logic.\n"
                    f"(Original: {original_error})"
                )
            elif "429" in original_error or "too many requests" in lower_error or "rate limit" in lower_error:
                error_msg = (
                    "This looks like a rate limit or temporary block.\n"
                    "Wait a bit and try again, reduce parallel downloads, or use browser cookies.\n\n"
                    f"(Original: {original_error})"
                )
            elif "timed out" in lower_error or "timeout" in lower_error or "temporarily unavailable" in lower_error:
                error_msg = (
                    "The download failed because of a network timeout or temporary outage.\n"
                    "Check your internet connection and site status, then try again.\n\n"
                    f"(Original: {original_error})"
                )
            elif ("sign in" in lower_error or "login" in lower_error or "private video" in lower_error
                  or ("not available" in lower_error and "format" not in lower_error)):
                error_msg = (
                    "This looks like a login, permission, private video, or removed video issue.\n"
                    "Check whether the page plays in your browser, then use browser cookies or cookies.txt if needed.\n\n"
                    f"(Original: {original_error})"
                )
            elif "requested format is not available" in lower_error or "no video formats" in lower_error or "no formats" in lower_error:
                error_msg = (
                    "The selected quality or format was not found.\n"
                    "Switch quality to Best or choose a lower resolution, then try again.\n\n"
                    f"(Original: {original_error})"
                )
            elif "supjav" in (url or "").lower() and (
                "403" in original_error
                or "forbidden" in lower_error
                or "cookie" in lower_error
                or "session" in lower_error
            ):
                error_msg = (
                    "The Supjav download was blocked.\n"
                    "This may be a site session check or temporary block, not necessarily a missing login cookie.\n"
                    "Even if the page opens in your browser, the video server can run separate checks.\n\n"
                    f"(Original: {original_error})"
                )
            elif "could not copy" in lower_error and "cookie database" in lower_error:
                error_msg = (
                    "Error: Could not access browser cookie database.\n"
                    "Close Chrome/Edge completely and try again.\n"
                    "If needed, use cookies.txt instead.\n\n"
                    f"{retry_note}\n"
                    f"(Original: {original_error})"
                )
            elif "dpapi" in lower_error:
                error_msg = (
                    "Error: Failed to decrypt browser cookies (DPAPI).\n"
                    "Try using a cookies.txt file instead.\n\n"
                    f"{retry_note}\n"
                    f"(Original: {original_error})"
                )
            elif "403" in original_error and "forbidden" in lower_error:
                if is_youtube:
                    error_msg = (
                        "Error: YouTube returned HTTP 403.\n"
                        "The server blocked this media request.\n"
                        "Try again later, or select an up-to-date cookies.txt file in the YouTube tab.\n\n"
                        f"{retry_note}\n"
                        f"(Original: {original_error})"
                    )
                elif options.get("cookie_file") or options.get("cookies_browser"):
                    error_msg = (
                        "Error: HTTP 403 even with authentication data.\n"
                        "Refresh cookies and try again.\n\n"
                        f"(Original: {original_error})"
                    )
                else:
                    error_msg = (
                        "Error: HTTP 403 forbidden.\n"
                        "Try browser cookies or a cookies.txt file.\n\n"
                        f"(Original: {original_error})"
                    )
            else:
                error_msg = f"Download failed: {original_error}"

            if logger:
                logger.error(f"Download failed: {error_msg}")
            return {"success": False, "error": error_msg}
