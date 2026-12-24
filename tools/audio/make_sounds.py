"""Cut the game's sounds from real recordings. Needs numpy, and ffmpeg on PATH.

python tools/audio/make_sounds.py        writes SourceArt/audio/*.wav, then run ue.py script import_audio.py
S_Spray      the nozzle: pressurised water, shaped to the hiss of the hose in the footage. Loop
S_HitSkin    the jet on wet skin: a bright, thin slap. Loop
S_HitMud     the jet on caked mud: dull and thick. Loop
S_HitFloor   the jet on wet concrete. Loop
S_Grunt_00.. relaxed grunts of one pig
S_Barn       birds outside and pigs breathing. Stereo loop
Sources: geysers and birds, National Park Service, public domain. Pig: felix.blume, freesound.org/s/158746, CC0.
"""
import pathlib, subprocess, urllib.request, wave
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC, OUT = ROOT / "SourceArt/audio/source", ROOT / "SourceArt/audio"
NPS = "https://www.nps.gov/nps-audiovideo/legacy/mp3/imr/avElement/yell-"
FILES = {"beehive": NPS + "090101GeyserHillBeehiveEruptionBinaural0101.mp3", "sawmill": NPS + "SawmillGeyser2.mp3", "vixen": NPS + "VixenGeyser150313.mp3",
         "paintpot": NPS + "FountainPaintPot.mp3", "birds": NPS + "YELLSORAVIRAWISN20150617T42.mp3", "pig": "https://cdn.freesound.org/previews/158/158746_1661766-hq.mp3"}
RATE = 48000
rng = np.random.default_rng(4)


def load(name, start, length, channels=1):
    path = SRC / f"{name}.mp3"
    if not path.exists():
        SRC.mkdir(parents=True, exist_ok=True)
        path.write_bytes(urllib.request.urlopen(urllib.request.Request(FILES[name], headers={"User-Agent": "asset-fetch/1.0"}), timeout=60).read())
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(start), "-t", str(length), "-i", str(path), "-ac", str(channels), "-ar", str(RATE), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    x = np.frombuffer(raw, "f4").astype("f8")
    return x.reshape(-1, channels).T if channels > 1 else x


def shape(x, points):
    """Gain curve in dB over frequency."""
    f = np.fft.rfftfreq(x.shape[-1], 1 / RATE)
    hz, db = zip(*points)
    return np.fft.irfft(np.fft.rfft(x) * 10 ** (np.interp(np.log2(np.maximum(f, 1)), np.log2(hz), db) / 20), x.shape[-1])


def level(x, hold=0.35, amount=0.7):
    """Evens out the slow swells of a geyser, so a loop does not breathe."""
    n = int(hold * RATE)
    k, y = np.hanning(2 * n + 1), np.pad(x ** 2, n, "reflect")
    m = len(y) + len(k)
    e = np.fft.irfft(np.fft.rfft(y, m) * np.fft.rfft(k / k.sum(), m), m)[2 * n:2 * n + len(x)]
    e = np.sqrt(np.maximum(e, 1e-12))
    return x * (np.median(e) / e) ** amount


def loop(x, fade=1.2):
    n = int(fade * RATE)
    t = np.linspace(0, np.pi / 2, n)
    y = x[..., :-n].copy()
    y[..., :n] = y[..., :n] * np.sin(t) + x[..., -n:] * np.cos(t)
    return y


def room(x, wet=0.25, seconds=0.9):
    """The barn: an open shed with a hard floor. Short, dull and a little uneven."""
    n = int(seconds * RATE)
    ir = rng.standard_normal(n) * np.exp(-np.arange(n) / RATE * 6.9 / seconds)
    ir[:int(0.012 * RATE)] = 0
    ir = shape(ir, [(20, -20), (200, 0), (2500, -3), (9000, -20), (24000, -40)])
    ir /= np.sqrt((ir ** 2).sum())
    m = len(x) + n
    tail = np.fft.irfft(np.fft.rfft(x, m) * np.fft.rfft(ir, m), m)
    return np.pad(x, (0, n)) + wet * tail


def save(name, x, rms=None, peak=0.89):
    if rms:
        x = x * 10 ** (rms / 20) / np.sqrt((x ** 2).mean())
    top = np.abs(x).max()
    x = x * min(1, peak / top) if rms else x * peak / top
    pcm = (np.atleast_2d(x).T * 32767).round().astype("<i2")
    with wave.open(str(OUT / f"{name}.wav"), "wb") as w:
        w.setnchannels(pcm.shape[1]), w.setsampwidth(2), w.setframerate(RATE)
        w.writeframes(pcm.tobytes())
    print("SOUND", name, pcm.shape, f"{20 * np.log10(np.sqrt((x ** 2).mean())):.1f} dB rms")


def grunts(count=8):
    x = shape(load("pig", 0, 50), [(20, -40), (60, -12), (90, 0), (5000, 0), (9000, -6), (24000, -30)])
    n = int(0.02 * RATE)
    e = np.sqrt((x[:len(x) // n * n].reshape(-1, n) ** 2).mean(1))
    on = np.convolve(e, np.ones(5) / 5, "same") > 0.16 * np.percentile(e, 98)
    edges = np.flatnonzero(np.diff(np.r_[0, on, 0]))
    spans = [(a, b) for a, b in edges.reshape(-1, 2) if 0.22 < (b - a) * 0.02 < 2.2]
    # The calm ones: not the loudest, spread over the recording.
    spans = sorted(sorted(spans, key=lambda s: e[s[0]:s[1]].max())[:max(count, int(len(spans) * 0.8))])
    for i, k in enumerate(np.linspace(0, len(spans) - 1, count).round().astype(int)):
        a, b = max(0, spans[k][0] - 2) * n, (spans[k][1] + 5) * n
        y = x[a:b].copy()
        f = int(0.03 * RATE)
        y[:f] *= np.linspace(0, 1, f)
        y[-3 * f:] *= np.linspace(1, 0, 3 * f)
        save(f"S_Grunt_{i:02d}", room(y, 0.35), peak=0.8)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    jet = level(load("beehive", 22, 13.2), 0.25, 0.85)
    save("S_Spray", loop(shape(jet, [(20, -60), (150, -30), (400, -16), (1000, -7), (2000, 0), (5000, 1), (8000, 9), (12000, 8), (16000, 0), (24000, -20)])), rms=-21)
    slap = level(load("sawmill", 24, 11.2), 0.3, 0.8)
    save("S_HitSkin", loop(shape(slap, [(20, -60), (120, -18), (400, -5), (1500, 2), (4000, 4), (9000, 5), (14000, 0), (24000, -20)])), rms=-20)
    thick = level(load("vixen", 10, 11.2), 0.3, 0.6)
    plop = load("paintpot", 20, 11.2)
    thick = thick / thick.std() + 0.9 * plop / plop.std()
    save("S_HitMud", loop(shape(thick, [(20, -40), (90, -8), (200, 2), (700, 2), (1800, -5), (4000, -14), (9000, -24), (24000, -40)])), rms=-20)
    floor = level(load("sawmill", 42, 11.2), 0.3, 0.8)
    save("S_HitFloor", loop(shape(floor, [(20, -60), (150, -14), (500, 0), (1500, 0), (3500, -2), (9000, -4), (24000, -24)])), rms=-21)
    grunts()
    length = 36.0
    birds = shape(load("birds", 0.3, length), [(20, -60), (900, -40), (1800, 0), (4000, -4), (7000, -14), (12000, -30)])
    breath = shape(load("pig", 56, 60), [(20, -60), (120, -12), (300, 0), (3000, -3), (8000, -20), (24000, -40)])
    n = len(birds)
    left, right = birds + 0.0, np.roll(birds, int(0.019 * RATE))
    for shift, pan, gain in ((0.0, 0.25, 1.0), (13.7, 0.8, 0.7), (21.9, 0.5, 0.45)):
        b = room(breath, 0.5)[int(shift * RATE):][:n] / breath.std() * birds.std() * 1.3 * gain
        left[:len(b)] += b * np.cos(pan * np.pi / 2)
        right[:len(b)] += b * np.sin(pan * np.pi / 2)
    save("S_Barn", loop(np.stack([left, right]), 3.0), rms=-34)


main()
