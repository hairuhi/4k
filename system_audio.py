"""WASAPI loopback capture, including silence and capture-time alignment."""
import queue
import threading
import time
import wave
import pyaudiowpatch as pa

SYSTEM_AUDIO = 'System audio (default speakers/headphones)'
DEVICE_PREFIX = 'System audio: '


def get_system_audio_devices():
    with pa.PyAudio() as audio:
        return [SYSTEM_AUDIO] + [DEVICE_PREFIX + d['name'] for d in audio.get_loopback_device_info_generator()]


def is_system_audio(device):
    return bool(device and (device == SYSTEM_AUDIO or device.startswith(DEVICE_PREFIX)))


class LoopbackCapture:
    def __init__(self, path, device):
        self.path = str(path)
        self.device = device
        self.audio = None
        self.stream = None
        self.writer = None
        self.error = None
        self.chunks = queue.Queue(maxsize=1000)
        self.frames = 0
        self.started_at = None

    def start(self):
        try:
            self.audio = pa.PyAudio()
            if self.device == SYSTEM_AUDIO:
                info = self.audio.get_default_wasapi_loopback()
            else:
                name = self.device[len(DEVICE_PREFIX):]
                info = next((d for d in self.audio.get_loopback_device_info_generator() if d['name'] == name), None)
                if info is None:
                    raise RuntimeError('Selected playback device is no longer available. Refresh the audio list.')
            self.device_name = info['name']
            self.rate = int(info['defaultSampleRate'])
            self.channels = min(2, int(info['maxInputChannels']))
            self.stream = self.audio.open(format=pa.paInt16, channels=self.channels, rate=self.rate,
                input=True, input_device_index=info['index'], frames_per_buffer=1024,
                stream_callback=self._callback, start=False)
            self.stream_start = self.stream.get_time()
            self.started_at = time.time()
            self.writer = threading.Thread(target=self._write, daemon=True)
            self.writer.start()
            self.stream.start_stream()
        except Exception:
            self.stop()
            raise

    def _callback(self, data, count, timing, status):
        if status & pa.paInputOverflow:
            self.error = 'System audio capture overflowed; close other heavy applications and retry.'
            return (None, pa.paAbort)
        try:
            position = max(0, round((timing['input_buffer_adc_time'] - self.stream_start) * self.rate))
            self.chunks.put_nowait((position, data))
        except queue.Full:
            self.error = 'Audio storage is too slow to keep up with recording.'
            return (None, pa.paAbort)
        return (None, pa.paContinue)

    def _write(self):
        try:
            with wave.open(self.path, 'wb') as output:
                output.setnchannels(self.channels)
                output.setsampwidth(2)
                output.setframerate(self.rate)
                while True:
                    item = self.chunks.get()
                    if item is None:
                        break
                    position, data = item
                    # Ignore small timestamp jitter; preserve long silent gaps.
                    if position - self.frames > self.rate // 20 or self.frames == 0:
                        self._silence(output, position - self.frames)
                    elif self.frames - position > self.rate // 20:
                        data = data[min(len(data), (self.frames - position) * self.channels * 2):]
                    output.writeframesraw(data)
                    self.frames += len(data) // (self.channels * 2)
                self._silence(output, round((time.time() - self.started_at) * self.rate) - self.frames)
        except Exception as exc:
            self.error = f'Could not save system audio: {exc}'

    def _silence(self, output, frames):
        while frames > 0:
            count = min(frames, self.rate)
            output.writeframesraw(bytes(count * self.channels * 2))
            self.frames += count
            frames -= count

    def stop(self):
        if self.stream is not None:
            try:
                self.stream.stop_stream()
            finally:
                self.stream.close()
                self.stream = None
        if self.writer is not None:
            if self.writer.is_alive():
                while self.writer.is_alive():
                    try:
                        self.chunks.put(None, timeout=0.2)
                        break
                    except queue.Full:
                        continue
                self.writer.join(30)
                if self.writer.is_alive():
                    self.error = 'Timed out while saving system audio.'
            self.writer = None
        if self.audio is not None:
            self.audio.terminate()
            self.audio = None
