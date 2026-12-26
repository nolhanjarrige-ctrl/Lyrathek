"""Refait lyra/music/styles.json : le classement des styles, appris sur des extraits de Deezer.

    pip install onnxruntime numpy "scikit-learn<1.14"
    python tools/learn_styles.py <dossier de travail> <model.onnx>

Chaque extrait de 30 s est écouté normal, accéléré et ralenti. Le script mesure d'abord le résultat sur
des artistes laissés de côté, puis apprend sur tout. Seuls les nombres appris sont gardés, aucun son.
"""
import base64
import json
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lyra.music import style_ear  # noqa: E402

# Le nom du style : (les mots à ajouter à une recherche de remix, des artistes)
STYLES = {
    "Funk brésilien": ("funk", ["MC Kevinho", "MC Fioti", "MC Hariel", "MC Livinho", "MC Ryan SP", "Mc Don Juan",
                                "DJ Arana", "MC GW", "Mc Pedrinho", "MC IG", "MC Davi", "Mc Kevin o Chris"]),
    "Phonk": ("phonk", ["Kordhell", "DVRST", "Hensonn", "INTERWORLD", "MoonDeity", "Ghostface Playa",
                        "PlayaPhonk", "Pharmacist", "LXST CXNTURY", "KSLV Noh", "Dxrk ダーク", "SHADXWBXRN"]),
    "Rap français": ("", ["Ninho", "SCH", "Jul", "Booba", "Damso", "Gazo"]),
    "Rap américain": ("", ["Kendrick Lamar", "Travis Scott", "J. Cole", "Eminem", "Drake", "2Pac"]),
    "Reggaeton": ("reggaeton remix", ["Bad Bunny", "Ozuna", "Daddy Yankee", "Karol G", "Maluma", "Don Omar",
                                      "Wisin & Yandel", "Feid", "Anuel AA"]),
    "Afrobeats": ("afro remix", ["Burna Boy", "Wizkid", "Davido", "Rema", "Asake", "Ayra Starr",
                                 "Tems", "Fireboy DML", "CKay"]),
    "House": ("house remix", ["Fisher", "Chris Lake", "Kerri Chandler", "MK", "John Summit", "Purple Disco Machine",
                              "Dom Dolla", "James Hype", "Vintage Culture"]),
    "Techno": ("techno remix", ["Charlotte de Witte", "Amelie Lens", "Adam Beyer", "Jeff Mills", "Enrico Sangiuliano",
                                "I Hate Models", "Reinier Zonneveld", "Klangkuenstler", "Alignment"]),
    "Drum and bass": ("drum and bass remix", ["Sub Focus", "Netsky", "Pendulum", "Andy C", "Dimension", "Noisia",
                                              "Wilkinson", "Hedex", "Bou"]),
    "Dubstep": ("dubstep remix", ["Skrillex", "Excision", "SVDDEN DEATH", "Virtual Riot", "Zomboy", "Subtronics",
                                  "Barely Alive", "Eptic", "Marauda"]),
    "Hardstyle": ("hardstyle remix", ["Headhunterz", "Brennan Heart", "Sub Zero Project", "D-Block & S-te-Fan",
                                      "Wildstylez", "Rebelion", "Da Tweekaz", "Coone", "Sound Rush"]),
    "Rock": ("", ["AC/DC", "Foo Fighters", "Queen", "Nirvana", "The Rolling Stones", "Arctic Monkeys"]),
    "Metal": ("", ["Metallica", "Slipknot", "Iron Maiden", "Gojira", "Pantera", "Slayer"]),
    "Jazz": ("", ["Miles Davis", "John Coltrane", "Bill Evans", "Dave Brubeck", "Herbie Hancock", "Thelonious Monk"]),
    "Classique": ("", ["Ludwig van Beethoven", "Frédéric Chopin", "Johann Sebastian Bach", "Wolfgang Amadeus Mozart",
                       "Antonio Vivaldi", "Claude Debussy"]),
    "Pop": ("", ["Dua Lipa", "Taylor Swift", "Katy Perry", "Angèle", "Ariana Grande", "Ed Sheeran"]),
    "R&B": ("", ["SZA", "Usher", "Alicia Keys", "Brent Faiyaz", "H.E.R.", "Mary J. Blige"]),
    "Reggae": ("", ["Bob Marley & The Wailers", "Burning Spear", "Alborosie", "Gregory Isaacs", "Chronixx",
                    "Peter Tosh"]),
    "Country": ("", ["Luke Combs", "Johnny Cash", "Chris Stapleton", "Dolly Parton", "Morgan Wallen", "Zach Bryan"]),
    "K-pop": ("", ["BLACKPINK", "BTS", "TWICE", "Stray Kids", "NewJeans", "aespa"]),
}
SONGS = 4                            # par artiste
# Vitesse et hauteur ensemble, comme les versions « sped up » et « slowed »
WAYS = {"normal": 1, "accéléré": 1.25, "ralenti": 0.85}


def ask(url):
    for _ in range(5):
        with urllib.request.urlopen(url, timeout=20) as r:
            d = json.load(r)
        if "error" not in d:
            return d["data"]
        time.sleep(2)
    raise RuntimeError(url)


def songs_of(style, name, folder):
    rows = ask("https://api.deezer.com/search/artist?limit=5&q=" + urllib.parse.quote(name))
    rows = [r for r in rows if r["name"].casefold() == name.casefold()]
    if not rows:
        print("artiste inconnu :", name)
        return []
    artist, out = max(rows, key=lambda r: r["nb_fan"]), []
    for t in ask(f"https://api.deezer.com/artist/{artist['id']}/top?limit=15"):
        if len(out) == SONGS or not t.get("preview") or t["artist"]["id"] != artist["id"]:
            continue
        path = folder / f"{t['id']}.mp3"
        if not path.exists():
            with urllib.request.urlopen(t["preview"], timeout=20) as r:
                path.write_bytes(r.read())
        if path.stat().st_size > 300_000:        # certains extraits durent une seconde
            out.append((style, name, path))
    return out


def listen(ear, path):
    """{façon: vecteurs}, gardés sur le disque : écouter est ce qui prend du temps."""
    kept = path.with_suffix(".npz")
    if not kept.exists():
        got = {}
        for way, speed in WAYS.items():
            af = f"aresample=48000,asetrate={round(48000 * speed)},aresample=48000" if speed != 1 else "anull"
            sound = style_ear.load(np, path, *((0, 30) if speed == 1 else (8, 10 * speed)), af)
            got[way] = np.array(ear.vectors(sound), np.float32).reshape(-1, 512)
        np.savez(kept, **got)
    return dict(np.load(kept))


def learn(rows, heard):
    from sklearn.linear_model import LogisticRegression
    x = [(v, s) for (s, _a, _p), h in zip(rows, heard) for vs in h.values() for v in vs]
    # chaque style compte autant, qu'il ait 6 artistes ou 12
    m = LogisticRegression(C=2, max_iter=1000, class_weight="balanced").fit(np.stack([v for v, _ in x]), [s for _, s in x])
    order = [list(m.classes_).index(s) for s in STYLES]
    return np.hstack([m.coef_, m.intercept_[:, None]])[order].astype("<f4")


def measure(rows, heard):
    names, folds, right = list(STYLES), 6, {w: [] for w in WAYS}
    artists = {s: list(dict.fromkeys(a for t, a, _ in rows if t == s)) for s in names}
    for k in range(folds):
        out = [artists[s].index(a) % folds == k for s, a, _ in rows]
        w = learn([r for r, o in zip(rows, out) if not o], [h for h, o in zip(heard, out) if not o])
        for (s, _a, _p), h, o in zip(rows, heard, out):
            for way in WAYS if o else ():
                if len(h[way]):
                    e = np.exp(h[way] @ w[:, :-1].T + w[:, -1])
                    p = (e / e.sum(1, keepdims=True)).mean(0)
                    best = [names[i] for i in np.argsort(-p)]
                    right[way].append((s, best[0], s in best[:2], p.max()))
    for way, got in right.items():
        print(f"{way} : juste {np.mean([s == b for s, b, *_ in got]):.0%}, dans les 2 premiers {np.mean([t for *_, t, _p in got]):.0%}")
        print("   ", ", ".join(f"{n} {np.mean([b == n for s, b, *_ in got if s == n]):.0%}"
                             f"/{np.mean([s == n for s, b, *_ in got if b == n]):.0%}" for n in names), "(trouvé/exact)")


def main(folder, model):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(6) as pool:
        rows = sum(pool.map(lambda x: songs_of(*x, folder), [(s, a) for s, (_w, l) in STYLES.items() for a in l]), [])
    print(len(rows), "extraits")
    ear = style_ear.Ear(model, threads=1)
    with ThreadPoolExecutor(4) as pool:
        heard = list(pool.map(lambda r: listen(ear, r[2]), rows))
    measure(rows, heard)
    style_ear.STYLES.write_text(json.dumps({
        "styles": {s: words for s, (words, _a) in STYLES.items()},
        "weights": base64.b64encode(learn(rows, heard).tobytes()).decode()}, ensure_ascii=False, indent=0) + "\n",
        encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
