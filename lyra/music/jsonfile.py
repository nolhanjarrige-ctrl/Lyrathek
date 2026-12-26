"""Un petit fichier JSON que plusieurs fils modifient : la file de travail et le site."""
import json
import threading
from contextlib import contextmanager


class JsonFile:
    def __init__(self, path, empty):
        """`empty` : list ou dict, le contenu d'un fichier absent."""
        self.path, self.empty = path, empty
        self.lock = threading.RLock()

    def _read(self):
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return self.empty()
        except ValueError:                       # abîmé : mis de côté, jamais écrasé
            aside = self.path.with_name(self.path.name + ".abime")
            self.path.replace(aside)
            print(f"[lyra] {self.path.name} est illisible : gardé dans {aside.name}", flush=True)
            return self.empty()

    def load(self):
        """Une copie du contenu, pour le lire seulement."""
        try:
            with self.lock:
                return self._read()
        except OSError as e:
            print(f"[lyra] {self.path.name} non lu : {e}", flush=True)
            return self.empty()

    def save(self, data):
        try:
            with self.lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
                tmp.replace(self.path)
        except Exception as e:
            print(f"[lyra] {self.path.name} non sauvé : {e}", flush=True)

    @contextmanager
    def edit(self):
        """with x.edit() as data : modifie le contenu sur place, sans qu'un autre fil
        puisse écrire entre la lecture et l'écriture."""
        with self.lock:
            try:
                data, readable = self._read(), True
            except OSError as e:                 # panne passagère : ne pas tout remplacer
                print(f"[lyra] {self.path.name} non lu : {e}", flush=True)
                data, readable = self.empty(), False
            yield data
            if readable:
                self.save(data)
