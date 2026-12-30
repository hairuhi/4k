"""Windows desktop recorder with graceful FFmpeg shutdown and validated output."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
import tempfile
from system_audio import LoopbackCapture, get_system_audio_devices, is_system_audio


class ScreenRecorder:
    def __init__(self, ffmpeg_path=None):
        base = Path(sys.executable if getattr(sys, 'frozen', False) else __file__).resolve().parent
        self.ffmpeg_path = str(ffmpeg_path or (base / 'ffmpeg.exe' if (base / 'ffmpeg.exe').exists() else shutil.which('ffmpeg') or 'ffmpeg.exe'))
        self.process = None
        self.thread = None
        self.is_recording = False
        self.last_output_path = None
        self.last_error = None
        self.last_success = False
        self._stop_event = threading.Event()
        self._queue_options = None
        self._lock = threading.Lock()

    def get_audio_devices(self):
        try:
            system_devices = get_system_audio_devices()
        except Exception:
            system_devices = []
        try:
            result = subprocess.run([self.ffmpeg_path, '-hide_banner', '-list_devices', 'true', '-f', 'dshow', '-i', 'dummy'], capture_output=True, encoding='utf-8', errors='replace', timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
            return system_devices + self.parse_audio_devices(result.stderr)
        except (OSError, subprocess.TimeoutExpired):
            return system_devices

    @staticmethod
    def parse_audio_devices(output):
        devices = []
        audio_section = False
        for line in output.splitlines():
            if 'DirectShow audio devices' in line:
                audio_section = True
            elif 'DirectShow video devices' in line:
                audio_section = False
            match = re.search(r'"([^"]+)"', line)
            if match and ('(audio)' in line or audio_section):
                name = match.group(1)
                if not name.startswith('@device_') and 'Alternative name' not in line and name not in devices:
                    devices.append(name)
        return devices

    def _input_queue_options(self):
        # 최신 FFmpeg(9.x)는 입력 앞의 -thread_queue_size 를 오류로 처리한다. 되는 버전에서만 쓴다.
        if self._queue_options is None:
            options = ['-thread_queue_size', '1024']
            try:
                probe = subprocess.run([self.ffmpeg_path, '-v', 'error', *options, '-f', 'lavfi', '-i', 'color=s=16x16:d=0.1', '-f', 'null', '-'],
                    stdin=subprocess.DEVNULL, capture_output=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
                self._queue_options = options if probe.returncode == 0 else []
            except (OSError, subprocess.TimeoutExpired):
                self._queue_options = []
        return self._queue_options

    def _build_recording_command(self, output_path, frame_rate=30, audio_device=None):
        cmd = [self.ffmpeg_path, '-hide_banner', '-y', *self._input_queue_options(), '-f', 'gdigrab', '-framerate', str(frame_rate), '-i', 'desktop']
        if audio_device:
            cmd += [*self._input_queue_options(), '-f', 'dshow', '-i', f'audio={audio_device}']
        cmd += ['-map', '0:v:0']
        if audio_device:
            cmd += ['-map', '1:a:0', '-c:a', 'aac', '-b:a', '192k']
        cmd += ['-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '23', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(output_path)]
        return cmd

    def _merge_system_audio(self, video, audio, output, offset, log_path):
        cmd = [self.ffmpeg_path, '-hide_banner', '-y', '-i', video]
        if offset >= 0:
            cmd += ['-ss', str(offset)]
        cmd += ['-i', audio]
        audio_filter = 'apad'
        if offset < 0:
            audio_filter = f'adelay={round(-offset * 1000)}:all=1,apad'
        cmd += ['-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy', '-af', audio_filter,
                '-c:a', 'aac', '-b:a', '192k', '-shortest', '-movflags', '+faststart', str(output)]
        with open(log_path, 'a', encoding='utf-8') as merge_log:
            merge_log.write(f'\nAudio offset: {offset:.6f} seconds\n')
            merge_log.flush()
            result = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=merge_log, timeout=600, creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode:
            raise RuntimeError(f'Could not combine video and system audio. See {log_path}')

    def _validate_output(self, require_audio=False):
        probe = Path(self.ffmpeg_path).with_name('ffprobe.exe')
        result = subprocess.run([str(probe), '-v', 'error', '-show_streams', '-show_format', '-of', 'json', self.last_output_path], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
        data = json.loads(result.stdout) if result.returncode == 0 else {}
        kinds = {s.get('codec_type') for s in data.get('streams', [])}
        return float(data.get('format', {}).get('duration', 0)) > 0 and 'video' in kinds and (not require_audio or 'audio' in kinds)

    def start_recording(self, output_path, resolution='1920x1080', frame_rate=30, audio_device=None, log_callback=None):
        with self._lock:
            if self.is_recording:
                return False
            self.is_recording = True
            self.last_output_path = str(output_path)
            self.last_error = None
            self.last_success = False
            self._stop_event.clear()

        def log(message):
            if log_callback:
                try:
                    log_callback(message)
                except Exception:
                    pass

        def run():
            loopback = None
            temporary_dir = None
            from app_paths import get_data_dir
            log_path = Path(get_data_dir()) / 'ffmpeg_recorder.log'
            try:
                Path(output_path).parent.mkdir(parents=True, exist_ok=True)
                recording_path = output_path
                if is_system_audio(audio_device):
                    temporary_dir = Path(tempfile.mkdtemp(prefix="recording_", dir=str(Path(output_path).parent)))
                    recording_path = str(temporary_dir / 'video.mp4')
                    loopback = LoopbackCapture(temporary_dir / 'system_audio.wav', audio_device)
                    loopback.start()
                    log(f'System audio: {loopback.device_name}')
                cmd = self._build_recording_command(recording_path, frame_rate, None if loopback else audio_device)
                with log_path.open('w', encoding='utf-8') as error_log:
                    error_log.write(f'Command: {subprocess.list2cmdline(cmd)}\n')
                    error_log.flush()
                    self.process = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=error_log, creationflags=subprocess.CREATE_NO_WINDOW)
                    log('Screen recording started.')
                    while self.process.poll() is None and not self._stop_event.wait(0.2):
                        if loopback and loopback.error:
                            self.last_error = loopback.error
                            break
                    if self.process.poll() is None:
                        try:
                            self.process.stdin.write(b'q\n')
                            self.process.stdin.flush()
                            self.process.wait(timeout=30)
                        except (OSError, subprocess.TimeoutExpired) as exc:
                            self.last_error = f'FFmpeg could not finish saving: {exc}'
                            self.process.kill()
                            self.process.wait(timeout=10)
                    if self.process.returncode != 0:
                        self.last_error = f'FFmpeg exited with code {self.process.returncode}. See {log_path}'
                if loopback:
                    loopback.stop()
                    if loopback.error:
                        self.last_error = loopback.error
                    if self.last_error is None:
                        log('Saving video with system audio...')
                        details = log_path.read_text(encoding='utf-8', errors='replace')
                        match = re.search(r'Duration: N/A, start: ([0-9.]+)', details)
                        if not match:
                            raise RuntimeError('Could not determine screen/audio timing. Temporary files are preserved.')
                        offset = float(match.group(1)) - loopback.started_at
                        self._merge_system_audio(recording_path, loopback.path, output_path, offset, log_path)
                if self.last_error is None:
                    if self._validate_output(require_audio=bool(audio_device)):
                        self.last_success = True
                    else:
                        self.last_error = f'The recording file is not playable. See {log_path}'
            except Exception as exc:
                self.last_error = str(exc)
            finally:
                if loopback:
                    try:
                        loopback.stop()
                    except Exception as exc:
                        self.last_success = False
                        self.last_error = str(exc)
                if temporary_dir and self.last_success:
                    try:
                        (temporary_dir / 'video.mp4').unlink(missing_ok=True)
                        (temporary_dir / 'system_audio.wav').unlink(missing_ok=True)
                        temporary_dir.rmdir()
                    except OSError:
                        log(f'Temporary files remain in {temporary_dir}')
                if self.process:
                    if self.process.poll() is None:
                        self.process.kill()
                        self.process.wait()
                    if self.process.stdin:
                        self.process.stdin.close()
                self.process = None
                log(f'Recording saved: {output_path}' if self.last_success else f'Recording failed: {self.last_error}')
                self.is_recording = False

        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()
        return True

    def stop_recording(self):
        if not self.is_recording:
            return False
        self._stop_event.set()
        return True
