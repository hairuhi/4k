from pathlib import Path
import argparse
import shutil
import subprocess
import customtkinter
import PyInstaller.__main__

root = Path(__file__).resolve().parent
source = root
parser = argparse.ArgumentParser()
parser.add_argument('--distpath', default=str(root / 'dist'))
args = parser.parse_args()
runtime = root / 'runtime'
runtime.mkdir(exist_ok=True)
node = runtime / 'node.exe'
if not node.exists():
    installed_node = shutil.which('node')
    if not installed_node:
        raise RuntimeError('Node.js 22+ is required to prepare the bundled YouTube runtime.')
    shutil.copy2(installed_node, node)
version = subprocess.check_output([str(node), '--version'], text=True).strip()
if int(version.lstrip('v').split('.')[0]) < 22:
    raise RuntimeError('Bundled Node.js must be version 22 or newer.')
PyInstaller.__main__.run([
    str(source / 'main.py'), '--name=Py4KDownloaderWindows', '--onedir', '--windowed',
    '--noconfirm', '--clean', f'--workpath={root / "build"}',
    f'--distpath={args.distpath}', f'--specpath={root}',
    f'--add-data={Path(customtkinter.__file__).parent};customtkinter',
    f'--runtime-hook={source / "pyi_runtime_utf8.py"}',
    '--collect-all=pyaudiowpatch', '--collect-all=curl_cffi', '--collect-all=yt_dlp', '--collect-all=yt_dlp_ejs',
    '--collect-all=playwright', '--copy-metadata=yt-dlp', '--copy-metadata=yt-dlp-ejs', '--icon=NONE',
])
app = Path(args.distpath) / 'Py4KDownloaderWindows'
for name in ['ffmpeg.exe', 'ffprobe.exe']:
    candidate = next((p for p in (root / name, root.parent / 'dist' / name, shutil.which(name)) if p and Path(p).exists()), None)
    if candidate:
        shutil.copy2(candidate, app / name)
shutil.copy2(node, app / 'node.exe')
guide = root / '사용안내.txt'
if guide.exists():
    shutil.copy2(guide, app / '사용안내.txt')
print(f'Built: {app}')
