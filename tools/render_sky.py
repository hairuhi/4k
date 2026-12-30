"""assets/sky 의 하늘 그림을 다시 만든다 (개발용, numpy·Pillow 필요).

하늘탭(haneul-tabs, MIT)의 src/Sky.cs 와 같은 색·노이즈 계산을 옮긴 것이다.
앱은 만들어 둔 그림만 읽으므로 실행할 때 numpy 가 필요하지 않다.
"""
from pathlib import Path

import numpy as np
from PIL import Image

W, H = 1920, 1200
OUT = Path(__file__).resolve().parent.parent / "assets" / "sky"

# top, high, mid, low, cloud, glow, cloud_amount, glow_amount, stars
TONES = {
    "night": (0x070C22, 0x111A40, 0x28305F, 0x565488, 0x8088C0, 0x9A83B8, 0.20, 0.22, 1),
    "dawn": (0x5F7DB8, 0x93A3D0, 0xD9BFD0, 0xFBD5B4, 0xFFF0EA, 0xFFD9A8, 0.52, 0.60, 0),
    "day": (0x2F78C4, 0x5FA0DC, 0xA3CBEA, 0xE3EDF0, 0xFFFFFF, 0xFFFDF2, 0.66, 0.30, 0),
    "dusk": (0x3F5590, 0x6A719F, 0xB48F98, 0xF0AE78, 0xFFD9BE, 0xFFB46E, 0.46, 0.70, 0),
}


def rgb(value):
    return np.array([value >> 16 & 255, value >> 8 & 255, value & 255], dtype=float)


def smooth(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929],
               [0.2119034982, 0.6806995451, 0.1073969566],
               [0.0883024619, 0.2817188376, 0.6299787005]])
M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468],
               [1.9779984951, -2.4285922050, 0.4505937099],
               [0.0259040371, 0.7827717662, -0.8086757660]])


def to_lab(color):
    c = color / 255
    linear = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return M2 @ np.cbrt(M1 @ linear)


def from_lab(lab):
    linear = np.clip((np.linalg.inv(M2) @ lab.T) ** 3, None, None)
    linear = np.clip(np.linalg.inv(M1) @ linear, 0, 1).T
    return 255 * np.where(linear <= 0.0031308, linear * 12.92, 1.055 * linear ** (1 / 2.4) - 0.055)


def hashed(x, y, seed):
    x, y = x.astype(np.int64), y.astype(np.int64)
    h = ((x * 374761393 + y * 668265263 + seed * 1274126177) & 0xFFFFFFFF).astype(np.uint64)
    h = ((h ^ (h >> np.uint64(13))) * np.uint64(1274126177)) & np.uint64(0xFFFFFFFF)
    return h ^ (h >> np.uint64(16))


def perlin(x, y, period, seed):
    xi, yi = np.floor(x), np.floor(y)
    fx, fy = x - xi, y - yi
    x0 = xi % period
    x1 = (x0 + 1) % period
    u = fx ** 3 * (fx * (fx * 6 - 15) + 10)
    v = fy ** 3 * (fy * (fy * 6 - 15) + 10)

    def grad(gx, gy, dx, dy):
        angle = hashed(gx, gy, seed) * (np.pi * 2 / 4294967296.0)
        return np.cos(angle) * dx + np.sin(angle) * dy

    a, b = grad(x0, yi, fx, fy), grad(x1, yi, fx - 1, fy)
    c, d = grad(x0, yi + 1, fx, fy - 1), grad(x1, yi + 1, fx - 1, fy - 1)
    top, bottom = a + (b - a) * u, c + (d - c) * u
    return top + (bottom - top) * v


def fbm(x, y, period, octaves, seed):
    total, amp = 0, 0.5
    for i in range(octaves):
        total = total + amp * perlin(x, y, period, seed + i * 17)
        x, y, period, amp = x * 2, y * 2, period * 2, amp * 0.5
    return total


def render(tone):
    top, high, mid, low, cloud, glow, cloud_amount, glow_amount, stars = tone
    n = 1024
    stops, at = [to_lab(rgb(c)) for c in (top, high, mid, low)], (0, 0.36, 0.72, 1.0)
    ramp = []
    for t in np.linspace(0, 1, n):
        k = 0 if t < at[1] else 1 if t < at[2] else 2
        f = (t - at[k]) / (at[k + 1] - at[k])
        f = f * 0.55 + smooth(f) * 0.45
        ramp.append(stops[k] + (stops[k + 1] - stops[k]) * f)
    ramp = from_lab(np.array(ramp))

    v0, u = np.meshgrid(np.linspace(0, 1, H), np.linspace(0, 1, W), indexing="ij")
    v = v0 + 0.16 * perlin(u * 2.2 + 3.1, v0 * 2.0 + 1.7, 64, 5) + 0.07 * (u - 0.5)
    px = ramp[(np.clip(v, 0, 1) * (n - 1)).astype(int)]
    dx, dy = (u - 0.70) * (W / H) * 0.62, v0 - 1.06
    amount = (glow_amount * np.exp(-(dx * dx + dy * dy) * 4.2))[..., None]
    px = px + (rgb(glow) - px) * amount

    if stars:
        rnd = np.random.default_rng(20)
        for _ in range(int(W * H / 9000)):
            sx, sy = rnd.random() * W, rnd.random() ** 1.4 * H * 0.86
            radius = 0.62 + rnd.random() ** 6 * 1.1
            alpha = stars * (0.28 + 0.72 * rnd.random() ** 2) * (1 - sy / H)
            y0, y1, x0, x1 = max(0, int(sy) - 3), min(H, int(sy) + 4), max(0, int(sx) - 3), min(W, int(sx) + 4)
            yy, xx = np.mgrid[y0:y1, x0:x1]
            k = alpha * np.exp(-((xx + 0.5 - sx) ** 2 + (yy + 0.5 - sy) ** 2) / radius ** 2 * 0.9)
            px[y0:y1, x0:x1] += (255 - px[y0:y1, x0:x1]) * k[..., None]

    # 구름: 맨 위 탭 줄과 맨 아래는 옅게, 가운데에서 가장 짙게
    band = 0.35 + 0.65 * np.exp(-(((v0 - 0.52) / 0.30) ** 2))
    x = u * 4
    wx, wy = fbm(x + 0.3, v0 * 3 + 9, 4, 3, 41), fbm(x + 1.9, v0 * 3 + 2, 4, 3, 77)
    soft = fbm(x + wx * 1.1, v0 * 4.2 + wy * 1.5, 4, 5, 11)
    wisp = fbm(x * 2 + wx * 2.6, v0 * 13 + wy * 3.0, 8, 4, 23)
    density = smooth((soft + 0.10) / 0.52) * (0.62 + 0.9 * (wisp + 0.18))
    density = (np.clip(density, 0, 1) * band * cloud_amount)[..., None]
    px = px + (rgb(cloud) - px) * density

    # 띠가 생기지 않도록 아주 옅은 입자를 섞는다
    px += np.random.default_rng(1).random(px.shape)
    return Image.fromarray(np.clip(px, 0, 255).astype(np.uint8))


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, tone in TONES.items():
        render(tone).save(OUT / f"{name}.jpg", quality=92, subsampling=0)
        print(name, (OUT / f"{name}.jpg").stat().st_size)
