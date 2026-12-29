#!/usr/bin/env python3
"""Składa folder WoT-Odtwarzacz: strona + dane wyciągnięte z zainstalowanej gry.

Gra jest potrzebna tylko tutaj, raz. Gotowy folder działa już bez niej.

    python3 src/build.py [--strona] [--tylko=TEKST] ["/ścieżka/do/World of Tanks/eu"]

--strona       przebuduj samą stronę, bez brył 3D
--bryly        wyeksportuj same bryły 3D, bez strony
--tylko=WZÓR   tylko mapy i czołgi pasujące do wyrażenia regularnego
--od-nowa      nadpisz bryły, które już są (domyślnie eksport się wznawia)
--procesy=N    ile procesów naraz (domyślnie 4, każdy bierze ok. 0,5 GB RAM)

Wymaga: Python 3.9+, Pillow, numpy.
"""
import base64, gettext, io, json, os, re, struct, sys, zipfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from pathlib import Path
from PIL import Image
import export3d

HERE = Path(__file__).resolve().parent
STEAM = Path.home() / ".local/share/Steam/steamapps/common/World of Tanks"
CLASSES = {"lightTank": "LT", "mediumTank": "MT", "heavyTank": "HT", "AT-SPG": "TD", "SPG": "SPG"}


def find_game():
    for a in sys.argv[1:]:
        if not a.startswith("--"):
            return Path(a)
    for p in [STEAM, *sorted(STEAM.glob("*"))]:
        if (p / "res/packages/scripts.pkg").is_file():
            return p
    sys.exit("Nie znalazłem gry. Podaj folder, w którym jest WorldOfTanks.exe.")


def packed(d):
    """Binarny XML BigWorld -> lista par (nazwa, wartość); wartość to tekst, liczba albo lista par."""
    if d[:4] != b"EN\xa1b":
        raise ValueError("to nie jest binarny XML")
    o, names = 5, []
    while True:
        e = d.index(0, o)
        s, o = d[o:e], e + 1
        if not s:
            break
        names.append(s.decode())

    def value(t, b):
        if t == 1:
            return b.decode("utf8", "replace")
        if t == 2:
            return int.from_bytes(b, "little", signed=True)
        if t == 3:
            f = struct.unpack(f"<{len(b) // 4}f", b)
            return f[0] if len(f) == 1 else list(f)
        if t == 5:  # tekst, który da się zapisać jako base64, np. "vertices"
            return base64.b64encode(b).decode()
        return bool(b) if t == 4 else None

    def node(o):
        n, own = struct.unpack_from("<HI", d, o)
        o += 6
        items = [("", own)]
        for _ in range(n):
            k, x = struct.unpack_from("<HI", d, o)
            items.append((names[k], x))
            o += 6
        out, p = [], 0
        for k, x in items:
            end, t = x & 0xFFFFFFF, x >> 28
            out.append((k, node(o + p) if t == 0 else value(t, d[o + p:o + end])))
            p = end
        return out

    return node(o)


def get(node, name, default=None):
    return next((v for k, v in node if k == name), default) if isinstance(node, list) else default


def vec(v):
    if isinstance(v, str):
        v = [float(x) for x in v.split()]
    return [round(x, 1) for x in v] if isinstance(v, list) and len(v) >= 2 and isinstance(v[0], float) else None


def blowfish_state():
    """Tablice Blowfisha po rozwinięciu klucza powtórek WoT (stałe to kolejne cyfry liczby pi)."""
    n = 18 + 1024
    one = 1 << (n * 32 + 64)

    def atan_inv(x):
        t = s = one // x
        k, sign = 3, -1
        while t:
            t //= x * x
            s += sign * (t // k)
            sign, k = -sign, k + 2
        return s

    frac = (4 * (4 * atan_inv(5) - atan_inv(239)) - 3 * one) >> 64
    w = [(frac >> (32 * (n - 1 - i))) & 0xFFFFFFFF for i in range(n)]
    key = bytes.fromhex("DE72BEA0DE04BEB1DEFEBEEFDEADBEEF") * 5
    for i in range(18):
        w[i] ^= int.from_bytes(key[4 * i:4 * i + 4], "big")
    m = 0xFFFFFFFF
    l = r = 0
    for i in range(0, n, 2):
        for j in range(16):
            l ^= w[j]
            r ^= (((w[18 + (l >> 24)] + w[274 + (l >> 16 & 255)] & m) ^ w[530 + (l >> 8 & 255)]) + w[786 + (l & 255)]) & m
            l, r = r, l
        l, r = r ^ w[17], l ^ w[16]
        w[i], w[i + 1] = l, r
    return base64.b64encode(struct.pack(f"<{n}I", *w)).decode()


def minimap(dds):
    im = Image.open(io.BytesIO(dds)).convert("RGB")
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=82, method=6)
    return base64.b64encode(buf.getvalue()).decode()


def read_maps(game, scripts):
    maps, images = {}, {}
    for name in scripts.namelist():
        m = re.fullmatch(r"scripts/arena_defs/(\d+_[^/]+)\.xml", name)
        if not m:
            continue
        pkg_path = game / "res/packages" / f"{m[1]}.pkg"
        if not pkg_path.is_file():
            continue
        root = packed(scripts.read(name))
        with zipfile.ZipFile(pkg_path) as pkg:
            have = set(pkg.namelist())

            def describe(node):
                out = {}
                box = get(node, "boundingBox")
                lo, hi = vec(get(box, "bottomLeft")), vec(get(box, "upperRight"))
                if lo and hi:
                    out["box"] = lo[:2] + hi[:2]
                img = get(node, "minimap")
                if isinstance(img, str) and img in have:
                    if img not in images:
                        images[img] = pkg.read(img)
                    out["img"] = img
                return out

            entry = describe(root)
            if "box" not in entry:
                continue
            entry["modes"] = {}
            for mode, node in get(root, "gameplayTypes", []):
                if not isinstance(node, list):
                    continue
                e = describe(node)
                bases = []
                for team, pts in get(node, "teamBasePositions", []) or []:
                    if team in ("team1", "team2") and isinstance(pts, list):
                        bases += [[int(team[-1]), *vec(p)[:2]] for _, p in pts if vec(p)]
                points = [[0, *vec(p)[:2]] for k, p in node if k == "controlPoint" and vec(p)]
                if bases + points:
                    e["bases"] = bases + points
                if e:
                    entry["modes"][mode] = e
            maps[m[1]] = entry
    with ThreadPoolExecutor() as pool:
        return maps, dict(zip(images, pool.map(minimap, images.values())))


def read_tanks(game, scripts):
    tanks = {}
    for name in scripts.namelist():
        m = re.fullmatch(r"scripts/item_defs/vehicles/([a-z]+)/list\.xml", name)
        if not m:
            continue
        mo = game / f"res/text/lc_messages/{m[1]}_vehicles.mo"
        tr = {}
        if mo.is_file():
            with mo.open("rb") as f:
                tr = gettext.GNUTranslations(f)._catalog
        for tank, node in packed(scripts.read(name)):
            if not isinstance(node, list) or not tank:
                continue
            tags = str(get(node, "tags", "")).split()
            cls = next((c for t, c in CLASSES.items() if t in tags), "")
            label = ""
            for field in ("shortUserString", "userString"):
                ref = str(get(node, field, "")).partition(":")[2]
                label = label or (tr.get(ref, "") if ref else "")
            tanks[f"{m[1]}:{tank}"] = [label, cls, get(node, "level", 0)]
    return tanks


PK = None  # indeks paczek, osobny w każdym procesie


def start_worker(folder):
    global PK
    PK = export3d.Packages(folder)


def tank_job(nation, tank, xml, ids, guns, out):
    export3d.export_tank(PK, packed, xml, ids, guns, f"{nation}:{tank}", out)


def map_job(pkg, name, geometry, out):
    export3d.export_map(PK, pkg, name, geometry, out)


def option(name, default):
    return next((a.split("=", 1)[1] for a in sys.argv if a.startswith(f"--{name}=")), default)


def export_all(game, scripts, maps, tanks, out):
    only, again = re.compile(option("tylko", "")), "--od-nowa" in sys.argv
    packages = game / "res/packages"
    have, jobs = set(scripts.namelist()), []
    for name in maps:
        if only.search(name) and (again or not (out / "mapy" / f"{name}.js").is_file()):
            geometry = get(packed(scripts.read(f"scripts/arena_defs/{name}.xml")), "geometry") or f"spaces/{name}"
            jobs.append((name, map_job, (packages / f"{name}.pkg", name, geometry, out)))
    shared = {}
    for key in tanks:
        nation, tank = key.split(":")
        path = f"scripts/item_defs/vehicles/{nation}/{tank}.xml"
        # Pomijamy manekiny szkoleniowe i kopie z kafejek, nie ma ich w zwykłych bitwach.
        if not only.search(key) or path not in have or re.search("MapsTraining|_IGR$|_bot$|_bob$", tank):
            continue
        if not again and (out / "czolgi" / f"{nation}-{tank}.js").is_file():
            continue
        if nation not in shared:
            comp = {k: packed(scripts.read(f"scripts/item_defs/vehicles/{nation}/components/{k}.xml"))
                    for k in ("chassis", "turrets", "guns")}
            ids = {k: {n: v for n, v in get(x, "ids", []) if n} for k, x in comp.items()}
            shared[nation] = ids, {k: v for k, v in get(comp["guns"], "shared", []) if k}
        jobs.append((key, tank_job, (nation, tank, scripts.read(path), *shared[nation], out)))
    failed = []
    with ProcessPoolExecutor(max_workers=int(option("procesy", min(4, os.cpu_count() or 1))), initializer=start_worker, initargs=(packages,)) as pool:
        futures = {pool.submit(f, *a): n for n, f, a in jobs}
        for i, f in enumerate(as_completed(futures), 1):
            if f.exception():
                failed.append(f"{futures[f]}: {type(f.exception()).__name__}: {f.exception()}")
            if i % 50 == 0 or i == len(futures):
                print(f"  {i}/{len(futures)}", flush=True)
    print(f"Bryły 3D: {len(jobs) - len(failed)} gotowych, {len(failed)} pominiętych")
    for f in failed:
        print("  pominięto", f)


def write_page(out, maps, images, tanks):
    data = json.dumps({"bf": blowfish_state(), "maps": maps, "images": images, "tanks": tanks},
                      ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    html = (HERE / "viewer.html").read_text("utf8")
    for mark, text in (("/*DATA*/null", data), ("/*VIEW3D*/", (HERE / "view3d.js").read_text("utf8"))):
        assert html.count(mark) == 1, mark
        html = html.replace(mark, text)
    page = out / "WoT-Odtwarzacz.html"
    page.write_text(html, "utf8")
    print(f"{page}: {page.stat().st_size / 1e6:.1f} MB, map: {len(maps)}, czołgów: {len(tanks)}")


def main():
    game = find_game()
    out = HERE.parent / "WoT-Odtwarzacz"
    out.mkdir(exist_ok=True)
    with zipfile.ZipFile(game / "res/packages/scripts.pkg") as scripts:
        maps, images = read_maps(game, scripts)
        tanks = read_tanks(game, scripts)
        if "--bryly" not in sys.argv:
            write_page(out, maps, images, tanks)
        if "--strona" not in sys.argv:
            export_all(game, scripts, maps, tanks, out / "dane")


if __name__ == "__main__":
    main()
