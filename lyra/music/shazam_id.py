"""
Reconnaissance d'un son façon Shazam.

recognize_file(path) -> {"artist", "title", "album", "cover"} ou None

- Essaie plusieurs extraits de 12 s (milieu, début, fin…) : Shazam rate
  souvent les intros, les passages calmes ou les voix par-dessus la musique.
  Enregistrement court (< 40 s) : fenêtres glissantes toutes les 4 s.
- Son bruité (gens qui parlent, voiture, bar…) : si rien n'est reconnu tel
  quel, on réessaie avec des versions « nettoyées » des extraits (débruitage
  ffmpeg afftdn, coupe des graves/aigus inutiles, voix écrasée par un
  compresseur, musique remontée dans les silences entre les mots).
- Dernier recours pour la voix par-dessus : Demucs (IA de séparation, si
  installé) retire la voix et on fait écouter la musique seule.
  Option lourde (~1 Go, 2 Go de mémoire), jamais installée d'office :
    pip install torch --index-url https://download.pytorch.org/whl/cpu
    pip install demucs numpy
  Désactiver : LYRA_DEMUCS=0.
- Moteur : shazamio (pip install shazamio). Secours : binaire `songrec`
  s'il est installé (apt install songrec / cargo).
- Dépend de ffmpeg/ffprobe (déjà là pour yt-dlp).
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from .. import config
from ..i18n import tr

SEG = 12  # secondes par extrait
BUDGET = 90  # secondes max pour toute la reconnaissance (essais de vitesse inclus)
CALL_TIMEOUT = 12  # secondes max par appel Shazam
PAUSE = 1.0        # pause entre deux appels (évite d'être ralenti par Shazam)

try:
    from shazamio import Shazam
except Exception:  # pragma: no cover
    Shazam = None

# shazamio ne ferme pas sa session aiohttp : avertissements sans conséquence
# (« Unclosed client session », « Aiohttp retry client was not closed »).
import logging
for _name in ("asyncio", "aiohttp", "aiohttp_retry"):
    logging.getLogger(_name).setLevel(logging.CRITICAL)


def _duration(path) -> float:
    try:
        p = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                            "format=duration", "-of", "csv=p=0", str(path)],
                           capture_output=True, text=True, timeout=30)
        return float(p.stdout.strip())
    except Exception:
        return 0.0


def _offsets(d: float) -> list[float]:
    if d <= SEG + 1:
        return [0.0]
    if d < 40:
        # Enregistrement court (micro, vocal) : fenêtres glissantes toutes les
        # 4 s, en partant du milieu (le début est souvent du bruit / du tâtonnement).
        offs = [round(o * 4.0, 1) for o in range(int((d - SEG) // 4) + 1)]
        if d - SEG - offs[-1] > 1:
            offs.append(round(d - SEG, 1))
        mid = (d - SEG) / 2
        return sorted(offs, key=lambda o: abs(o - mid))[:5]
    cand = [d * 0.40, d * 0.20, 0.0, d * 0.60, d * 0.80]
    out = []
    for o in cand:
        o = max(0.0, min(o, d - SEG))
        if all(abs(o - x) > SEG / 2 for x in out):
            out.append(round(o, 1))
    return out[:5]


def _cut(src, off, dst, af=None) -> bool:
    p = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(off), "-t",
                        str(SEG), "-i", str(src), "-ac", "1",
                        *(["-af", af] if af else []), "-ar", "16000",
                        str(dst)], capture_output=True, timeout=60)
    return p.returncode == 0 and Path(dst).exists() and Path(dst).stat().st_size > 1000


def _parse(out: dict) -> dict | None:
    t = (out or {}).get("track") or {}
    title, artist = (t.get("title") or "").strip(), (t.get("subtitle") or "").strip()
    if not title:
        return None
    album = None
    for sec in t.get("sections") or []:
        for m in sec.get("metadata") or []:
            if (m.get("title") or "").lower() in ("album", "albums"):
                album = m.get("text")
    imgs = t.get("images") or {}
    return {"artist": artist, "title": title, "album": album,
            "cover": imgs.get("coverarthq") or imgs.get("coverart")}


async def _shazamio(wavs, deadline=None):
    sz = Shazam()
    for w in wavs:
        if deadline and time.time() > deadline:
            return None
        try:
            hit = _parse(await asyncio.wait_for(sz.recognize(str(w)), CALL_TIMEOUT))
        except asyncio.TimeoutError:
            print(f"[shazam] pas de réponse en {CALL_TIMEOUT}s", flush=True)
            hit = None
        except Exception as e:
            print(f"[shazam] erreur {type(e).__name__} : {e}", flush=True)
            hit = None
        if hit:
            return hit
        await asyncio.sleep(PAUSE)          # ne pas mitrailler le service
    return None


def _songrec(wavs):
    exe = shutil.which("songrec")
    if not exe:
        return None
    for w in wavs:
        p = subprocess.run([exe, "audio-file-to-recognized-song", str(w)],
                           capture_output=True, text=True, timeout=60)
        try:
            hit = _parse(json.loads(p.stdout))
        except Exception:
            hit = None
        if hit:
            return hit
    return None


async def _track_about(tid):
    return await Shazam().track_about(track_id=int(tid))


def track_info(track_id) -> dict | None:
    """Lien shazam.com/track/<id> -> {"artist","title","album","cover"}."""
    if Shazam is None:
        return None
    try:
        t = asyncio.run(_track_about(track_id))
    except Exception as e:
        print(f"[shazam] track_about {track_id} : {e}", flush=True)
        return None
    return _parse({"track": t}) if isinstance(t, dict) else None


def available() -> bool:
    return Shazam is not None or shutil.which("songrec") is not None


# Son bruité : versions nettoyées des extraits (essayées après l'écoute brute).
# Shazam ne garde que les « pics » du spectre entre ~250 et 5 500 Hz : on coupe
# le reste, on retire le bruit de fond régulier (afftdn suit le bruit), on
# écrase les pics de voix (compresseur) et on remonte la musique entre les mots
# (dynaudnorm). Ordre = du plus doux au plus fort.
CLEAN_FILTERS = [
    ("débruité",
     "highpass=f=120,lowpass=f=5500,afftdn=nr=18:nf=-35:tn=1,"
     "dynaudnorm=f=150:g=15"),
    ("voix écrasée",
     "highpass=f=120,lowpass=f=5500,afftdn=nr=25:nf=-30:tn=1,"
     "acompressor=threshold=0.05:ratio=10:attack=2:release=60:makeup=4,"
     "dynaudnorm=f=100:g=9"),
    ("bande voix atténuée",
     "highpass=f=120,lowpass=f=5500,afftdn=nr=18:nf=-35:tn=1,"
     "equalizer=f=1000:t=o:w=1.6:g=-9,dynaudnorm=f=150:g=15"),
    # Musique très faible sous un bruit de fond : débruitage fort, puis on
    # remonte fortement le volume (la musique repasse au-dessus du souffle).
    ("musique faible remontée",
     "highpass=f=150,lowpass=f=5000,afftdn=nr=40:nf=-25:tn=1,"
     "afftdn=nr=20:nf=-30:tn=1,dynaudnorm=f=75:g=31:p=0.95:m=30,"
     "alimiter=limit=0.9"),
]
CLEAN_SEGMENTS = 3   # extraits nettoyés par filtre (les plus au milieu)

# Demucs (séparation voix / musique) : lourd, donc seulement en dernier
# recours, sur 30 s max, une séparation à la fois sur la machine.
DEMUCS_MAX = 20       # secondes séparées (autour du milieu) — ~35 s sur 2 cœurs
DEMUCS_EXTRA = 60     # secondes de budget en plus quand Demucs tourne
DEMUCS_LOCK = config.TMP_DIR / "demucs.lock"


def demucs_ok() -> bool:
    if not config.DEMUCS:
        return False
    try:
        return (importlib.util.find_spec("demucs") is not None
                and importlib.util.find_spec("torch") is not None)
    except Exception:
        return False


DEMUCS_MIXES = [            # (nom, pistes gardées)
    ("sans voix", ("drums", "bass", "other")),
    ("voix seule", ("vocals",)),          # chanteur, si le bruit n'est pas de la parole
    ("batterie + basse", ("drums", "bass")),
]


def _demucs_stems(src, outdir, dur) -> dict:
    """Sépare la musique (Demucs) et écrit un wav mono 16 kHz par mélange de
    DEMUCS_MIXES dans outdir. Renvoie {nom: chemin}."""
    import fcntl
    import numpy as np
    import torch
    from demucs.apply import apply_model
    from demucs.pretrained import get_model

    span = min(dur, DEMUCS_MAX) if dur > 0 else DEMUCS_MAX
    off = max(0.0, (dur - span) / 2) if dur > 0 else 0.0
    sr = 44100
    p = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(round(off, 1)),
                        "-t", str(span), "-i", str(src), "-ac", "2", "-ar",
                        str(sr), "-f", "f32le", "-"], capture_output=True,
                       timeout=60)
    if p.returncode or len(p.stdout) < sr * 8:
        return {}
    audio = np.frombuffer(p.stdout, dtype=np.float32).reshape(-1, 2).T.copy()
    # Musique très faible : on remonte le niveau AVANT la séparation
    pk = float(np.abs(audio).max()) or 1.0
    audio = audio / pk * 0.9
    t0 = time.time()
    with open(DEMUCS_LOCK, "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)          # une séparation à la fois
        torch.set_num_threads(max(1, os.cpu_count() or 1))
        model = get_model("htdemucs")
        model.eval()
        wav = torch.from_numpy(audio)
        ref = wav.mean(0)
        mean, std = ref.mean(), ref.std() + 1e-8
        with torch.no_grad():
            out = apply_model(model, ((wav - mean) / std)[None], device="cpu",
                              shifts=0, split=True, overlap=0.25,
                              progress=False, num_workers=0)[0]
        out = out * std + mean
        names = list(model.sources)
        del model
    res = {}
    for i, (name, keep) in enumerate(DEMUCS_MIXES):
        mix = sum(out[names.index(k)] for k in keep if k in names)
        mono = mix.mean(0).numpy().astype(np.float32)
        peak = float(np.abs(mono).max())
        if peak < 1e-4:                         # piste vide (ex. pas de chant)
            continue
        mono = (mono / peak * 0.9).astype(np.float32)
        dst = Path(outdir) / f"demucs{i}.wav"
        p = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar",
                            str(sr), "-ac", "1", "-i", "-", "-ar", "16000",
                            str(dst)], input=mono.tobytes(),
                           capture_output=True, timeout=60)
        if p.returncode == 0 and dst.exists():
            res[name] = dst
    print(f"[shazam] Demucs : séparé en {int(time.time() - t0)}s "
          f"({span:.0f}s d'audio)", flush=True)
    return res


# Versions « sped up / nightcore / slowed » : Shazam ne les reconnaît pas.
# On les remet à vitesse normale (rééchantillonnage = vitesse + hauteur, comme
# la plupart des edits TikTok) avec les facteurs les plus courants.
SPEED_FACTORS = [1.25, 1.15, 1.35, 1.10, 0.85, 0.80]


def _cut_speed(src, off, factor, dst) -> bool:
    """Extrait SEG/factor s puis ramène à la vitesse d'origine -> ~SEG s."""
    rate = int(round(16000 / factor))
    p = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(off), "-t",
                        str(round(SEG / factor, 2)), "-i", str(src), "-ac", "1",
                        "-af", f"aresample=16000,asetrate={rate},aresample=16000",
                        str(dst)], capture_output=True, timeout=60)
    return p.returncode == 0 and Path(dst).exists() and Path(dst).stat().st_size > 1000


def _key(hit):
    return ((hit.get("artist") or "").lower().strip(),
            (hit.get("title") or "").lower().strip())


async def _shazamio_all(wavs, deadline=None):
    """Écoute TOUS les extraits ; s'arrête dès que 2 donnent le même morceau."""
    sz, hits = Shazam(), []
    for w in wavs:
        if deadline and time.time() > deadline:
            break
        try:
            hit = _parse(await asyncio.wait_for(sz.recognize(str(w)), CALL_TIMEOUT))
        except Exception:
            hit = None
        if hit:
            hits.append(hit)
            if sum(_key(h) == _key(hit) for h in hits) >= 2:
                break
        await asyncio.sleep(PAUSE)
    return hits


def _run_vote(wavs, deadline=None):
    """Après un traitement fort (nettoyage, Demucs), un seul extrait peut
    « entendre » un faux morceau : on compte combien d'extraits sont d'accord.
    Renvoie (hit, votes) ou (None, 0)."""
    hits = []
    if Shazam is not None and wavs:
        try:
            hits = asyncio.run(_shazamio_all(wavs, deadline))
        except Exception as e:
            print(f"[shazam] échec shazamio : {e}", flush=True)
    if not hits:
        h = _songrec(wavs)
        return (h, 1) if h else (None, 0)
    best = max(hits, key=lambda h: sum(_key(x) == _key(h) for x in hits))
    return best, sum(_key(x) == _key(best) for x in hits)


def _run(wavs, deadline=None):
    hit = None
    if Shazam is not None:
        try:
            hit = asyncio.run(_shazamio(wavs, deadline))
        except Exception as e:
            print(f"[shazam] échec shazamio : {e}", flush=True)
    return hit or _songrec(wavs)


def recognize_file(path, try_speeds=True, max_segments=5,
                   try_clean=True) -> dict | None:
    """Renvoie {"artist","title","album","cover","speed","clean","sure"} ou None.
    sure = False : un seul extrait a entendu ce morceau après un traitement
    fort (peut être un faux positif) -> à proposer, pas à télécharger d'office.
    speed = None si reconnu tel quel, sinon le facteur détecté (ex. 1.25 =
    l'extrait était accéléré de 25 %). clean = None, ou le nom du nettoyage
    qui a permis de reconnaître un son bruité."""
    if not available():
        return None
    t0 = time.time()
    deadline = t0 + BUDGET
    dur = _duration(path)
    offs = _offsets(dur)[:max_segments]
    with tempfile.TemporaryDirectory() as tmp:
        wavs = []
        for i, off in enumerate(offs):
            w = Path(tmp) / f"seg{i}.wav"
            if _cut(path, off, w):
                wavs.append(w)
        if not wavs:
            print("[shazam] audio illisible (ffmpeg)", flush=True)
            return None
        hit = _run(wavs, deadline)
        if hit:
            hit["speed"], hit["clean"], hit["sure"] = None, None, True
            return hit
        print(f"[shazam] rien tel quel ({len(wavs)} extraits)", flush=True)
        weak = None              # meilleur résultat à 1 seul extrait (pas sûr)
        if try_clean:
            for k, (name, af) in enumerate(CLEAN_FILTERS):
                if time.time() > deadline:
                    break
                cw = []
                for i, off in enumerate(offs[:CLEAN_SEGMENTS]):
                    w = Path(tmp) / f"c{k}_{i}.wav"
                    if _cut(path, off, w, af):
                        cw.append(w)
                hit, votes = _run_vote(cw, deadline) if cw else (None, 0)
                if hit and (votes >= 2 or len(cw) == 1):
                    print(f"[shazam] reconnu après nettoyage « {name} » "
                          f"({votes} extrait(s) d'accord)", flush=True)
                    hit["speed"], hit["clean"], hit["sure"] = None, name, True
                    return hit
                if hit and not weak:
                    weak = dict(hit, speed=None, clean=name, sure=False)
                    print(f"[shazam] « {name} » : 1 seul extrait entend "
                          f"{hit['artist']} — {hit['title']} (pas sûr)", flush=True)
            print("[shazam] rien de sûr après nettoyage du bruit", flush=True)
            if demucs_ok() and time.time() < deadline + DEMUCS_EXTRA:
                deadline += DEMUCS_EXTRA
                try:
                    stems = _demucs_stems(path, tmp, dur)
                except Exception as e:
                    print(f"[shazam] Demucs : échec {type(e).__name__} : {e}",
                          flush=True)
                    stems = {}
                # Séparation lente : laisser au moins 30 s à Shazam
                if stems:
                    deadline = max(deadline, time.time() + 30)
                for j, (name, m) in enumerate(stems.items()):
                    md = _duration(m)
                    dw = []
                    for i, off in enumerate(_offsets(md)[:3]):
                        w = Path(tmp) / f"d{j}_{i}.wav"
                        if _cut(m, off, w, "dynaudnorm=f=150:g=15"):
                            dw.append(w)
                    hit, votes = _run_vote(dw, deadline) if dw else (None, 0)
                    if hit and (votes >= 2 or (weak and _key(weak) == _key(hit))):
                        print(f"[shazam] reconnu par Demucs « {name} » "
                              f"({votes} extrait(s) d'accord)", flush=True)
                        hit["speed"], hit["clean"], hit["sure"] = None, "voix retirée", True
                        return hit
                    if hit and not weak:
                        weak = dict(hit, speed=None, clean="voix retirée", sure=False)
                        print(f"[shazam] Demucs « {name} » : 1 seul extrait entend "
                              f"{hit['artist']} — {hit['title']} (pas sûr)", flush=True)
            if not weak:
                print("[shazam] rien non plus sans la voix", flush=True)
        if not try_speeds:
            return weak
        # 2 extraits (milieu + début) × facteurs de vitesse
        for f in SPEED_FACTORS:
            if time.time() > deadline:
                print(f"[shazam] temps écoulé ({BUDGET}s), j'arrête", flush=True)
                return weak
            vw = []
            for i, off in enumerate(offs[:2]):
                off2 = max(0.0, min(off, max(0.0, dur - SEG / f)))
                w = Path(tmp) / f"v{f}_{i}.wav"
                if _cut_speed(path, off2, f, w):
                    vw.append(w)
            hit = _run(vw, deadline) if vw else None
            if hit:
                print(f"[shazam] reconnu en corrigeant la vitesse ×{f}", flush=True)
                hit["speed"], hit["clean"], hit["sure"] = f, None, True
                return hit
        print(f"[shazam] rien non plus en corrigeant la vitesse "
              f"({int(time.time() - t0)}s)", flush=True)
        return weak


def unsure_msg(hit):
    """Résultat pas sûr (son très bruité) : on propose, on ne télécharge pas."""
    return (tr("🤔 Pas sûr : j'ai peut-être entendu « {artist} — {title} », mais le son est "
               "trop faible ou trop bruité pour en être certain.\nSi c'est bien ça, tape ce "
               "titre. Sinon, réessaie plus près de la source (téléphone près de "
               "l'enceinte), pendant le refrain.",
               artist=hit['artist'], title=hit['title']))


def speed_note(hit):
    if (hit or {}).get("clean") == "voix retirée":
        return tr(" (voix par-dessus : reconnu après avoir retiré la voix)")
    if (hit or {}).get("clean"):
        return tr(" (son bruité : reconnu après nettoyage)")
    f = (hit or {}).get("speed")
    if not f:
        return ""
    return (tr(" (l'extrait était accéléré, je prends l'original)") if f > 1
            else tr(" (l'extrait était ralenti, je prends l'original)"))
