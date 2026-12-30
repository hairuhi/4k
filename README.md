# 하늘담기 (v2.1.0)

Windows용 통합 동영상 다운로드 및 화면/시스템 오디오 녹화 프로그램입니다. 예전 이름은 Py 4K Downloader이며, 쓰던 설정은 그대로 이어집니다.

## 주요 기능

- **동영상 주소 다운로드 (통합 탭)**: YouTube, X(Twitter), Instagram, TikTok, 강의 사이트 등 다양한 URL을 붙여넣어 MP4(영상) / MP3(오디오)로 다운로드
- **채널 / 재생목록 일괄 다운로드**: 시작 번호와 개수를 지정해 일괄 대기열 추가
- **Udemy 지원**: 브라우저 쿠키 또는 `cookies.txt` 파일 찾아보기 지원
- **화면 녹화 + 시스템 오디오 (WASAPI 루프백)**: 별도 가상 오디오 장치(스테레오 믹스) 없이 컴퓨터 재생 소리 자동 캡처
- **Windows 안전 파일명 처리**: 긴 제목과 특수문자(`?`, `:`, `*`, `"` 등)를 자동 정리해 260자 경로 초과 오류 방지
- **모던 UI & 편의 기능**:
  - [하늘탭](https://github.com/hairuhi/haneul-tabs)과 같은 디자인: 하늘 바탕 위의 유리 카드와 알약 탭
  - 하늘은 새벽 / 낮 / 노을 / 밤 중에 고르거나 지금 시각에 맞춰 바뀌게 설정
  - 모든 저장 폴더 / `cookies.txt` 경로에 **폴더 찾아보기 / 파일 찾아보기 / 열기** 버튼 제공
  - 설정의 **업데이트 확인** 버튼으로 GitHub(`version.txt` 및 최신 Release) 버전 비교 및 업데이트

## 요구 사항

- Python 3.12+ (소스 실행 시)
- `ffmpeg.exe`, `ffprobe.exe` (앱 폴더 또는 시스템 `PATH`)
- Node.js 22+ (YouTube EJS 런타임용)

## 설치 및 실행

```bash
pip install -r requirements.txt
python main.py
```

## Windows 실행 파일 빌드

```bash
pip install pyinstaller
python build_windows.py
```

## 테스트

```bash
python -m unittest discover -p "test_*.py" -v
python download_self_test.py --youtube
```
