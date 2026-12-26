"""L'écoute d'un son par CLAP, dans un programme à part : python -m lyra.music.style_ear <dossier> <son>.

À part, pour rendre au serveur toute la mémoire prise (environ 280 Mo) dès que c'est fini, et pour
qu'un plantage n'arrête que lui. Écrit en JSON {style: probabilité}, le plus probable d'abord.
"""
import base64
import json
import subprocess
import sys
from pathlib import Path

STYLES = Path(__file__).with_name("styles.json")
RATE, WINDOW, HOP, FFT = 48000, 480000, 480, 1024       # ce que CLAP attend : 10 s à 48 kHz
PASSAGES = 3
LOW, HIGH, BANDS = 50, 14000, 64


def bands(np):
    """Les 64 bandes de fréquences de CLAP (échelle mel de Slaney)."""
    def to_mel(f):
        return f * 3 / 200 if f < 1000 else 15 + np.log(f / 1000) * 27 / np.log(6.4)
    mel = np.linspace(to_mel(LOW), to_mel(HIGH), BANDS + 2)
    edges = np.where(mel < 15, mel * 200 / 3, 1000 * np.exp((mel - 15) * np.log(6.4) / 27))
    freqs = np.linspace(0, RATE / 2, FFT // 2 + 1)[:, None]
    low, mid, high = edges[:-2], edges[1:-1], edges[2:]
    return np.maximum(0, np.minimum((freqs - low) / (mid - low), (high - freqs) / (high - mid))) * 2 / (high - low)


def picture(np, sound, mel):
    """L'image d'un passage de 10 s, telle que CLAP la lit."""
    if len(sound) < WINDOW:                      # trop court : répété, puis complété de silence
        sound = np.tile(sound, WINDOW // len(sound))
        sound = np.pad(sound, (0, WINDOW - len(sound)))
    frames = np.lib.stride_tricks.sliding_window_view(np.pad(sound, FFT // 2, mode="reflect"), FFT)[::HOP]
    power = np.abs(np.fft.rfft(frames * np.hanning(FFT + 1)[:-1])) ** 2
    return (10 * np.log10(np.maximum(power @ mel, 1e-10))).astype(np.float32)


def load(np, path, start=0, seconds=45, af="anull"):
    p = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(start), "-t", str(seconds), "-i", str(path), "-vn",
                        "-af", af, "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"], capture_output=True, timeout=60)
    return np.frombuffer(p.stdout[:len(p.stdout) // 4 * 4], np.float32)


def passages(sound):
    """Jusqu'à 3 passages de 10 s, répartis dans le son."""
    if len(sound) <= WINDOW:
        return [sound]
    n = min(PASSAGES, -(-len(sound) // WINDOW))
    return [sound[(k := round((len(sound) - WINDOW) * i / (n - 1))):k + WINDOW] for i in range(n)]


class Ear:
    def __init__(self, model, threads=2):
        import numpy
        import onnxruntime
        self.np = numpy
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        options.enable_cpu_mem_arena = False     # un peu plus lent, moins de mémoire
        self.session = onnxruntime.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])
        self.mel = bands(numpy)

    def vectors(self, sound):
        """Ce que CLAP retient de chaque passage : 512 nombres."""
        np, out = self.np, []
        for part in passages(sound):
            if len(part) < RATE or np.abs(part).max() < 1e-3:       # moins d'une seconde, ou du silence
                continue
            v = self.session.run(["audio_embeds"], {"input_features": picture(np, part, self.mel)[None, None]})[0][0]
            out.append(v / np.linalg.norm(v))
        return out


def styles_of(np, vectors):
    """{style: probabilité}, d'après le classement appris par tools/learn_styles.py."""
    d = json.loads(STYLES.read_text(encoding="utf-8"))
    names = list(d["styles"])
    w = np.frombuffer(base64.b64decode(d["weights"]), "<f4").reshape(len(names), -1)
    x = np.stack(vectors) @ w[:, :-1].T + w[:, -1]
    p = np.exp(x - x.max(1, keepdims=True))
    p = (p / p.sum(1, keepdims=True)).mean(0)
    return {names[i]: round(float(p[i]), 3) for i in np.argsort(-p)}


def main(folder, path):
    folder = Path(folder)
    sys.path.insert(0, str(folder / "lib"))
    ear = Ear(folder / "model.onnx")
    vectors = ear.vectors(load(ear.np, path))
    print(json.dumps(styles_of(ear.np, vectors) if vectors else {}, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:])
