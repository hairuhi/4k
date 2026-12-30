import json
from pathlib import Path
import sys
import time
import math
import struct
import wave
import winsound
import subprocess
import audioop
from system_audio import SYSTEM_AUDIO, is_system_audio
from screen_recorder import ScreenRecorder
from app_paths import get_data_dir


def run():
    folder = Path(get_data_dir()) / 'system_audio_diagnostics'
    folder.mkdir(parents=True, exist_ok=True)
    results = {}
    try:
        # Initialize the actual application too, catching missing packaged imports/Qt data.
        from main import App, create_application
        application = create_application()
        window = App()
        results["gui_audio_default"] = window.audio_menu.value()
        assert window.audio_menu.value() == SYSTEM_AUDIO
        application.processEvents()
        window.close()
        results['gui_initialization'] = True
        recorder = ScreenRecorder()
        results['audio_devices'] = recorder.get_audio_devices()
        results['tests'] = []
        microphones = [d for d in results['audio_devices'] if not is_system_audio(d)]
        for name, device in [('silent', None), ('system_audio', SYSTEM_AUDIO)] + ([('microphone', microphones[0])] if microphones else []):
            output = folder / f'{name}.mp4'
            assert recorder.start_recording(str(output), audio_device=device)
            assert not recorder.start_recording(str(folder / 'duplicate.mp4'))
            if device == SYSTEM_AUDIO:
                tone = folder / 'test_tone.wav'
                with wave.open(str(tone), 'wb') as wav:
                    wav.setparams((1, 2, 48000, 0, 'NONE', 'not compressed'))
                    wav.writeframes(b''.join(struct.pack('<h', round(4000 * math.sin(2 * math.pi * 880 * i / 48000))) for i in range(48000)))
                time.sleep(2)
                winsound.PlaySound(str(tone), winsound.SND_FILENAME)
                time.sleep(2)
                winsound.PlaySound(str(tone), winsound.SND_FILENAME)
                time.sleep(1)
            else:
                time.sleep(3)
            recorder.stop_recording()
            recorder.thread.join(50)
            assert not recorder.is_recording, 'Recorder did not stop'
            results['tests'].append({'name': name, 'success': recorder.last_success, 'error': recorder.last_error, 'path': str(output)})
            assert recorder.last_success, recorder.last_error
            if device == SYSTEM_AUDIO:
                pcm = subprocess.check_output([recorder.ffmpeg_path, '-v', 'error', '-i', str(output), '-vn', '-ac', '1', '-ar', '8000', '-f', 's16le', '-'], creationflags=subprocess.CREATE_NO_WINDOW)
                results['system_audio_peak'] = audioop.max(pcm, 2)
                samples = struct.unpack('<' + 'h' * (len(pcm) // 2), pcm)
                matches = []
                for i in range(0, len(samples) - 800, 800):
                    block = samples[i:i+800]
                    energy = sum(x*x for x in block)
                    if energy < 800 * 10**2:
                        continue
                    real = sum(x * math.cos(2*math.pi*880*j/8000) for j,x in enumerate(block))
                    imag = sum(x * math.sin(2*math.pi*880*j/8000) for j,x in enumerate(block))
                    ratio = 2*(real*real+imag*imag)/(800*energy)
                    if ratio > 0.3:
                        matches.append(round(i/8000, 2))
                results['test_tone_detected_at_seconds'] = matches
                assert len(matches) >= 4, 'The playback test tone was not present in the saved video audio.'
                assert any(t < 3 for t in matches) and any(t > 4 for t in matches), 'Audio timing or silent-gap handling failed.' 
        # A device error must not be reported as a saved recording.
        recorder.start_recording(str(folder / 'invalid.mp4'), audio_device='__nonexistent_test_device__')
        recorder.thread.join(25)
        if recorder.is_recording:
            recorder.stop_recording()
            recorder.thread.join(50)
        assert not recorder.last_success and recorder.last_error
        results['failure_detection'] = True
        results['success'] = True
    except Exception as exc:
        results['success'] = False
        results['error'] = repr(exc)
    (folder / 'self_test.json').write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
    return 0 if results['success'] else 1
