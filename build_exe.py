import PyInstaller.__main__
import os
import shutil

# Clean up previous build artifacts
if os.path.exists('build'):
    shutil.rmtree('build', ignore_errors=True)
if os.path.exists('dist'):
    shutil.rmtree('dist', ignore_errors=True)

PyInstaller.__main__.run([
    'main.py',
    '--name=Py4KDownloader',
    '--onefile',
    '--windowed',
    '--noconfirm',
    '--clean',
    '--workpath=./build_release', # Avoid locked build folder
    '--add-data=assets;assets',
    '--icon=NONE', # 아이콘이 있다면 설정, 없으면 기본
])

# Build 완료 후 ffmpeg 파일 복사
print("Copying FFmpeg binaries to dist folder...")
dist_dir = os.path.join(os.getcwd(), 'dist')
if not os.path.exists(dist_dir):
    os.makedirs(dist_dir)

for binary in ['ffmpeg.exe', 'ffprobe.exe']:
    src = os.path.join(os.getcwd(), binary)
    if not os.path.exists(src):
        # Check parent directory
        src = os.path.join(os.path.dirname(os.getcwd()), binary)
    
    dst = os.path.join(dist_dir, binary)
    if os.path.exists(src):
        shutil.copy2(src, dst)
        print(f"Copied {binary} to {dist_dir}")
    else:
        print(f"Warning: {binary} not found in source or parent directory.")

