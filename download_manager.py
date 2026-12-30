import concurrent.futures
import threading
from core import DownloaderCore


class DownloadTask:
    def __init__(self, future, cancel_event):
        self.future = future
        self.cancel_event = cancel_event

    def cancel(self):
        self.cancel_event.set()
        return self.future.cancel()

    def cancelled(self):
        return self.cancel_event.is_set() or self.future.cancelled()


class DownloadManager:
    def __init__(self, max_workers=3):
        self.executor = concurrent.futures.ThreadPoolExecutor(max_workers=max_workers)
        self.downloader = DownloaderCore()
        self.tasks = []

    def submit_download(self, url, options, progress_callback=None, completion_callback=None):
        """
        Submit a download job to the thread pool.
        Calling DownloadTask.cancel() cancels queued or in-progress work.
        """
        cancel_event = threading.Event()
        future = self.executor.submit(self._download_task, url, options, progress_callback, cancel_event)
        task = DownloadTask(future, cancel_event)

        if completion_callback:
            def _done_callback(f):
                if f.cancelled():
                    completion_callback({"success": False, "cancelled": True, "error": "Download cancelled by user."})
                    return
                try:
                    completion_callback(f.result())
                except Exception as exc:
                    completion_callback({"success": False, "error": f"Error while running task: {exc}"})
            future.add_done_callback(_done_callback)

        self.tasks.append(task)
        return task

    def _download_task(self, url, options, progress_callback, cancel_event):
        """
        Run the actual download.
        """
        return self.downloader.download(url, options, progress_callback, cancel_event=cancel_event)

    def shutdown(self):
        for task in self.tasks:
            if not task.future.done():
                task.cancel()
        self.executor.shutdown(wait=False)
