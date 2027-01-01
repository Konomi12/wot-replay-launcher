"""Eksport brył 3D z plików gry: mapy (teren, budynki, drzewa, woda) i czołgi.

Każda mapa i każdy czołg to osobny plik .js, bo strona otwarta z dysku (file://)
może wczytać skrypt, ale nie może pobrać zwykłego pliku. W środku jest base64
z deflate: u32 długość JSON-a, JSON z opisem, potem surowe tablice.
"""
import base64, io, json, re, struct, zipfile, zlib
import numpy as np
from PIL import Image

LAYER = 256  # rozmiar warstwy w tablicy tekstur budynków


class Packages:
    """Wspólny indeks plików ze wszystkich paczek gry (bez wariantów HD)."""

    def __init__(self, folder):
        self.zips, self.where = {}, {}
        for p in sorted(folder.glob("*.pkg")):
            if "_hd" in p.name or not re.match(r"(\d|h\d|shared|misc|vehicles)", p.name):
                continue
            z = self.zips[p.name] = zipfile.ZipFile(p)
            for n in z.namelist():
                self.where.setdefault(n.lower(), (p.name, n))

    def __contains__(self, name):
        return name.lower() in self.where

    def read(self, name):
        pkg, real = self.where[name.lower()]
        return self.zips[pkg].read(real)


class Blob:
    def __init__(self):
        self.parts, self.size = [], 0

    def add(self, data):
        data = data.tobytes() if isinstance(data, np.ndarray) else data
        off = self.size
        pad = -len(data) % 4
        self.parts.append(data + b"\0" * pad)
        self.size += len(data) + pad
        return [off, len(data)]

    def save(self, path, key, meta):
        j = json.dumps(meta, separators=(",", ":")).encode()
        j += b" " * (-len(j) % 4)
        raw = struct.pack("<I", len(j)) + j + b"".join(self.parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Najpierw plik tymczasowy, żeby przerwany eksport nie zostawił uszkodzonego.
        tmp = path.with_suffix(".tmp")
        tmp.write_text(f'WOT3D({json.dumps(key)},"{base64.b64encode(zlib.compress(raw, 6)).decode()}")')
        tmp.replace(path)


def sections(d):
    """Sekcje pliku .primitives_processed: nazwa -> (początek, długość)."""
    n, = struct.unpack_from("<I", d, len(d) - 4)
    o, end, p, out = len(d) - 4 - n, len(d) - 4, 4, {}
    while o < end:
        size, = struct.unpack_from("<I", d, o)
        ln, = struct.unpack_from("<I", d, o + 20)
        out[d[o + 24:o + 24 + ln].decode()] = (p, size)
        o += 24 + (ln + 3 & ~3)
        p += size + 3 & ~3
    return out


def read_vertices(d, o):
    head = d[o:o + 64].split(b"\0")[0]
    if head.startswith(b"BPVT"):
        fmt = d[o + 68:o + 132].split(b"\0")[0].decode()
        n, = struct.unpack_from("<I", d, o + 132)
        o += 136
    else:
        fmt = head.decode()
        n, = struct.unpack_from("<I", d, o + 64)
        o += 68
    packed = fmt.endswith("pc")
    body = fmt.split("/")[-1].removesuffix("pc")
    if not body.startswith("xyznuv"):
        raise ValueError("nieznany format wierzchołków " + fmt)
    extra = body[6:]
    stride = 12 + (4 if packed else 12) + 8
    if "iii" in extra:
        stride += 8 if packed else 12
    if "tb" in extra:
        stride += 8 if packed else 24
    if extra.startswith("r"):
        stride += 4
    v = np.frombuffer(d, np.uint8, n * stride, o).reshape(n, stride)
    pos = v[:, :12].copy().view("<f4")
    if packed:
        nrm = (v[:, 12:15].astype(np.float32) - 127) / 127
        uv = v[:, 16:24].copy().view("<f4")
    else:
        nrm = v[:, 12:24].copy().view("<f4")
        uv = v[:, 24:32].copy().view("<f4")
    if "iii" in extra:  # bryły z kośćmi (działa, podwozia) mają odwróconą oś Z
        pos, nrm = pos * (1, 1, -1), nrm * (1, 1, -1)
    return pos.astype(np.float32), nrm.astype(np.float32), uv


def read_indices(d, o):
    wide = d[o:o + 6] == b"list32"
    ni, ng = struct.unpack_from("<II", d, o + 64)
    idx = np.frombuffer(d, "<u4" if wide else "<u2", ni, o + 72).astype(np.uint32)
    g = o + 72 + ni * (4 if wide else 2)
    return idx, [struct.unpack_from("<4I", d, g + 16 * k) for k in range(ng)]


def compact(pos, nrm, uv, idx):
    used, inv = np.unique(idx, return_inverse=True)
    return pos[used], nrm[used], uv[used], inv.astype(np.uint32).ravel()


def pack_vertices(pos, nrm, uv, layer):
    """16 bajtów: pozycja u16x3 w pudełku bryły, warstwa u16, normalna i8x3, zapas, uv half x2."""
    lo, hi = pos.min(0), pos.max(0)
    size = np.maximum(hi - lo, 1e-4)
    v = np.zeros(len(pos), np.dtype([("p", "<u2", 3), ("l", "<u2"), ("n", "i1", 3), ("z", "i1"), ("t", "<f2", 2)]))
    v["p"] = np.round((pos - lo) / size * 65535)
    v["l"] = layer
    v["n"] = np.clip(np.round(nrm * 127), -127, 127)
    v["t"] = np.clip(uv, -2000, 2000)
    return v, [round(float(x), 4) for x in lo], [round(float(x), 4) for x in size]


def open_image(pk, name):
    for n in (name, re.sub(r"\.(png|tga)$", ".dds", name)):
        if n in pk:
            return Image.open(io.BytesIO(pk.read(n)))
    return None


def webp(im, quality=78):
    b = io.BytesIO()
    im.save(b, "WEBP", quality=quality, method=4)
    return b.getvalue()


# ---------------------------------------------------------------- mapy

def fnv(s):
    h = 0x811C9DC5
    for c in s.encode():
        h = (h ^ c) * 0x01000193 & 0xFFFFFFFF
    return h


class Space:
    """space.bin: spis sekcji, w każdej tablice poprzedzone parą (rozmiar wpisu, liczba)."""

    def __init__(self, d):
        self.d, self.sec = d, {}
        n, = struct.unpack_from("<I", d, 20)
        for i in range(n):
            m, _, o, _, l, _ = struct.unpack_from("<4s5I", d, 24 + 24 * i)
            self.sec[m.decode()] = (o, l)

    def strings(self, name):
        o, _ = self.sec[name]
        s, c = struct.unpack_from("<II", self.d, o)
        base = o + 12 + s * c
        out = {}
        for i in range(c):
            h, a, n = struct.unpack_from("<3I", self.d, o + 8 + i * s)
            out[h] = self.d[base + a:base + a + n].decode("utf8", "replace")
        return out

    def tables(self, name):
        if name not in self.sec:
            return []
        p, l = self.sec[name]
        end, out = p + l, []
        while p + 8 <= end:
            s, c = struct.unpack_from("<II", self.d, p)
            if s % 4 or s > 4096 or p + 8 + s * c > end:
                break
            out.append(np.frombuffer(self.d, "<u4", s * c // 4, p + 8).reshape(c, s // 4))
            p += 8 + s * c
        return out


def png_heights(b):
    im = np.array(Image.open(io.BytesIO(b[36:])).convert("RGBA"))
    return np.frombuffer(im.tobytes(), "<i4").reshape(im.shape[:2]) * 0.001


def terrain(pkg, base, names, space, blob):
    o, _ = space.sec["BWT2"]
    step, x0, x1, z0, z1 = struct.unpack_from("<f4i", space.d, o + 4)
    nx, nz = x1 - x0 + 1, z1 - z0 + 1
    grid = holes = None
    for cz in range(nz):
        for cx in range(nx):
            n = f"{base}{x0 + cx & 0xFFFF:04x}{z0 + cz & 0xFFFF:04x}o.cdata_processed"
            if n not in names:
                continue
            with zipfile.ZipFile(io.BytesIO(pkg.read(n))) as c:
                have = set(c.namelist())
                h = png_heights(c.read("terrain2/heights"))
                q = h.shape[0] - 5
                if grid is None:
                    N = q
                    grid = np.zeros((nz * N + 1, nx * N + 1), np.float32)
                    holes = np.zeros((nz * N, nx * N), np.uint8)
                if q != N:  # kafel o innej gęstości
                    k = np.linspace(2, h.shape[0] - 3, N + 1).round().astype(int)
                    h = h[np.ix_(k, k)]
                else:
                    h = h[2:-2, 2:-2]
                grid[cz * N:cz * N + N + 1, cx * N:cx * N + N + 1] = h
                if "terrain2/holes" in have:
                    raw = c.read("terrain2/holes")
                    raw = zlib.decompress(raw[12:]) if raw[1:4] == b"piz" else raw
                    w, hh = struct.unpack_from("<2I", raw, 4)
                    bits = np.unpackbits(np.frombuffer(raw, np.uint8, offset=16), bitorder="little")
                    bits = bits[:len(bits) // hh * hh].reshape(hh, -1)[:, :w]
                    if w % N == 0 or N % w == 0:
                        k = np.arange(N) * w // N
                        holes[cz * N:(cz + 1) * N, cx * N:(cx + 1) * N] = bits[np.ix_(k, k)]
    if grid is None:
        raise ValueError("brak terenu")
    lo, hi = float(grid.min()), float(grid.max())
    g = np.round((grid - lo) / max(hi - lo, 1e-3) * 65535).astype("<u2")
    meta = {"x": x0 * step, "z": z0 * step, "cell": step / N, "w": grid.shape[1], "h": grid.shape[0],
            "lo": lo, "hi": hi, "heights": blob.add(g)}
    if holes.any():
        meta["holes"] = blob.add(holes)
    return meta


class Textures:
    """Zbiera tekstury do tablicy warstw LAYER x LAYER."""

    def __init__(self, pk, blob):
        self.pk, self.blob, self.ids, self.meta = pk, blob, {}, []

    def get(self, name, tint=None, alpha=False):
        key = (name, tint, alpha)
        if key not in self.ids:
            self.ids[key] = self.load(*key)
        return self.ids[key]

    def load(self, name, tint, alpha):
        if len(self.meta) >= 1000:
            return 0
        im = open_image(self.pk, name) if name else None
        if im is None:
            im = Image.new("RGB", (LAYER, LAYER), tuple(int(110 * t) for t in tint or (1, 1, 1)))
        else:
            im = im.convert("RGBA" if alpha else "RGB").resize((LAYER, LAYER), Image.BOX)
            if tint:
                a = np.array(im).astype(np.float32)
                a[..., :3] *= tint
                im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), im.mode)
        self.meta.append(self.blob.add(webp(im, 72)))
        return len(self.meta) - 1


def material(space, mats, props, vecs, strings, pk, tex, i):
    if i >= len(mats) or mats[i][1] == 0xFFFFFFFF:
        return None
    _, a, b, _ = (int(x) for x in mats[i])
    p = {}
    for h, t, v in props[a:b + 1]:
        name = strings.get(int(h))
        if name:
            p[name] = strings.get(int(v), "") if t == 6 else (int(t), int(v))
    vec = lambda n: vecs[p[n][1]].view("<f4") if n in p and p[n][0] == 5 and p[n][1] < len(vecs) else None
    if p.get("diffuseMap"):
        cut = p.get("alphaTestEnable", (0, 0))[1] & 0xFF
        return tex.get(p["diffuseMap"], None, bool(cut))
    tint = vec("g_tile0Tint")
    tint = tuple(round(float(np.clip(x, 0, 2)), 2) for x in tint[:3]) if tint is not None else None
    if p.get("albedoHeightTile0"):
        return tex.get(p["albedoHeightTile0"], tint)
    if p.get("atlasAlbedoHeight"):
        name = p["atlasAlbedoHeight"] + "_processed"
        if name in pk:
            tiles = [t.decode() for t in re.findall(rb"[\w./\- ]+\.(?:png|tga|dds)", pk.read(name))]
            ix = vec("g_atlasIndexes")
            k = int(ix[0]) if ix is not None and 0 <= ix[0] < len(tiles) else 0
            if tiles:
                t = tiles[k]
                dds = re.sub(r"/([^/]+)\.\w+$", r"/dds/\1.dds", t)
                return tex.get(dds if dds in pk else t, tint)
    if "glassMap" in p:
        return tex.get("", (0.35, 0.42, 0.45))
    first = next((v for k, v in p.items() if isinstance(v, str) and v.endswith("_AM.dds")), None)
    return tex.get(first) if first else None


def models(space, pk, blob, tex):
    st, geo = space.strings("BWST"), space.strings("BWSG")
    mo, ma, mi = space.tables("BSMO"), space.tables("BSMA"), space.tables("BSMI")
    lods, lod_items, items = mo[0], mo[8], mo[9]
    xf = mi[0].view("<f4")
    ids = mi[3][:, 0].astype(int)
    visible = (mi[2][:, 0] & 1) == 1  # bit 0: zwykła bitwa
    cache, out, inst = {}, [], []

    def prim(name):
        if name not in cache:
            cache.clear()
            d = pk.read(name)
            cache[name] = (d, sections(d))
        return cache[name]

    def build(m, lod):
        """Bryła na danym poziomie szczegółów, wszystkie materiały razem."""
        P, N, U, L, X, base = [], [], [], [], [], 0
        a, b = (int(x) for x in lod_items[lod])
        for it in items[a:b + 1]:
            vn, pn = geo.get(int(it[4])) or st.get(int(it[4])), geo.get(int(it[5])) or st.get(int(it[5]))
            if not vn or not pn:
                continue
            layer = material(space, ma[0], ma[2], ma[4], st, pk, tex, int(it[2]))
            if layer is None:
                continue
            f, _, vs = vn.partition(".primitives/")
            ps = pn.partition(".primitives/")[2]
            f += ".primitives_processed"
            if f not in pk:
                continue
            d, sec = prim(f)
            if vs not in sec or ps not in sec:
                continue
            idx, groups = read_indices(d, sec[ps][0])
            if int(it[3]) >= len(groups):
                continue
            s, n, _, _ = groups[int(it[3])]
            if not n:
                continue
            p, nn, u, x = compact(*read_vertices(d, sec[vs][0]), idx[s:s + n * 3])
            P.append(p); N.append(nn); U.append(u); L.append(np.full(len(p), layer)); X.append(x + base)
            base += len(p)
        if not P:
            return None
        return np.concatenate(P), np.concatenate(N), np.concatenate(U), np.concatenate(L), np.concatenate(X)

    for m in range(len(lods)):
        which = np.nonzero((ids == m) & visible)[0]
        if not len(which):
            continue
        a, b = (int(x) for x in lods[m])
        # Dwa poziomy: z bliska (najwyżej ok. 6000 trójkątów) i z daleka.
        near = far = None
        try:
            for lod in range(a, b + 1):
                g = build(m, lod)
                if g is None:
                    continue
                if near is None or len(near[4]) > 18000:
                    near = g
                elif len(g[4]) < len(near[4]) * 0.6:
                    far = g
                    if len(g[4]) < 900:
                        break
        except (ValueError, KeyError, struct.error, IndexError):
            pass
        if near is None:
            continue
        entry = {"n": len(which), "lods": []}
        for g in (near, far):
            if g is None:
                continue
            v, lo, size = pack_vertices(g[0], g[1], g[2], g[3])
            entry["lods"].append({"lo": lo, "size": size, "v": blob.add(v), "i": blob.add(g[4].astype("<u4"))})
        inst.append(xf[which].reshape(-1, 4, 4)[:, :, :3])  # wiersze: osie X, Y, Z, przesunięcie
        out.append(entry)
    tree_out, tree_inst = trees(space, pk, blob, tex)
    out += tree_out
    inst += tree_inst
    all_inst = np.concatenate(inst).astype("<f4") if inst else np.zeros((0, 4, 3), "<f4")
    return out, blob.add(all_inst)


def tree_blocks(d):
    """Siatki z pliku .srt (SpeedTree 6). Format nie ma jawnego spisu, więc szukamy ciągów
    indeksów (zaczynają się od 0 i rosną po kolei), a wierzchołki leżą tuż przed nimi."""
    ext = struct.unpack_from("<6f", d, 20)
    a = np.frombuffer(d, "<u2", len(d) // 2)
    first = np.nonzero((a[:-2] == 0) & (a[1:-1] > 0) & (a[1:-1] <= 3) & (a[2:] > 0) & (a[2:] <= 3) & (a[1:-1] != a[2:]))[0]
    out, end = [], 1000
    for i in first:
        if i < end:
            continue
        tail = a[i:].astype(np.int64)
        top = np.maximum.accumulate(tail)
        bad = np.nonzero(tail[1:] > top[:-1] + 3)[0]
        n = (int(bad[0]) + 1 if len(bad) else len(tail)) // 3 * 3
        nv = int(tail[:n].max()) + 1 if n else 0
        if n < 60 or nv < 20:
            continue
        for stride in (48, 40, 44, 36, 32, 52, 56, 64, 28, 24):
            o = 2 * int(i) - nv * stride
            if o < 1000:
                continue
            h = np.frombuffer(d, "<f2", nv * stride // 2, o).reshape(nv, -1).astype(np.float32)
            p, uv = h[:, :3], h[:, 4:6]
            if (np.isfinite(p).all() and np.isfinite(uv).all() and abs(uv).max() < 60
                    and all(ext[k] - .6 <= p[:, k].min() and p[:, k].max() <= ext[k + 3] + .6 for k in range(3))
                    and np.ptp(p, axis=0).max() > .08 * max(ext[k + 3] - ext[k] for k in range(3))):
                out.append((stride, p, uv, tail[:n].astype(np.uint32)))
                end = i + n
                break
    return out


def tree_model(pk, name, tex):
    d = pk.read(name)
    blocks = tree_blocks(d)
    if not blocks:
        return None
    # Rodzaj bloku wynika z długości wierzchołka: liście, kora albo niewidoczna bryła pomocnicza.
    kinds = ["leaf" if b[0] in (44, 48, 52) else "bark" if b[0] in (32, 36, 40) else "" for b in blocks]
    if not any(kinds):
        return None
    # Kolejny poziom szczegółów zaczyna się tam, gdzie wraca pierwszy rodzaj bloku.
    n0 = len(blocks[0][1])
    cuts = [0] + [i for i in range(1, len(blocks)) if kinds[i] == kinds[0]
                  and (len(blocks[i][1]) <= n0 if kinds[0] else len(blocks[i][1]) == n0)]
    folder = name.rsplit("/", 1)[0] + "/"
    dds = [t.decode() for t in dict.fromkeys(re.findall(rb"[\w.-]+_AM\.dds", d)) if b"illboard" not in t]
    dds = [folder + t for t in dds if folder + t in pk]
    if not dds:
        return None
    alphas = {t: np.array(open_image(pk, t).convert("RGBA").resize((256, 256)))[..., 3] for t in dds}

    barks = [t for t in dds if "bark" in t.lower()]
    leaves = [t for t in dds if t not in barks] or dds

    def pick(kind, uv, idx):
        """Z kilku tekstur liści bierze tę, która w miejscach trójkątów jest najmniej przezroczysta."""
        if kind == "bark" and barks:
            return barks[0]
        c = uv[idx].reshape(-1, 3, 2).mean(1) % 1
        x, y = (np.clip((c[:, k] * 256).astype(int), 0, 255) for k in (0, 1))
        return max(leaves, key=lambda t: float(alphas[t][y, x].mean()))

    lods, height = [], max(p[:, 1].max() for _, p, _, _ in blocks)
    for k in range(min(2, len(cuts))):
        P, N, U, L, X, F, base = [], [], [], [], [], [], 0
        for i in range(cuts[k], cuts[k + 1] if k + 1 < len(cuts) else len(blocks)):
            if not kinds[i]:
                continue
            _, p, uv, idx = blocks[i]
            t = pick(kinds[i], uv, idx)
            leaf = kinds[i] == "leaf"
            mid = np.array([p[:, 0].mean(), height * .35 if leaf else 0, p[:, 2].mean()], np.float32)
            n = p - mid
            if not leaf:
                n[:, 1] = 0
            n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-6
            P.append(p); N.append(n); U.append(uv); X.append(idx + base)
            L.append(np.full(len(p), tex.get(t, None, leaf))); F.append(np.full(len(p), 127 if leaf else 0))
            base += len(p)
        if P:
            lods.append([np.concatenate(v) for v in (P, N, U, L, X, F)])
    return lods or None


def trees(space, pk, blob, tex):
    """Zwraca bryły drzew i ich macierze, w tym samym układzie co models()."""
    t = space.tables("SpTr")
    if not t or t[0].shape[1] < 17:
        return [], []
    st, out, inst, r = space.strings("BWST"), [], [], t[0]
    for h in np.unique(r[:, 16]):
        name = st.get(int(h), "")
        if name not in pk:
            continue
        try:
            lods = tree_model(pk, name, tex)
        except (struct.error, ValueError, KeyError):
            lods = None
        if not lods:
            print("  drzewo nieodczytane:", name, flush=True)
            continue
        rows = r[r[:, 16] == h]
        entry = {"n": len(rows), "lods": [], "tree": 1}
        for p, n, uv, layer, idx, leaf in lods:
            v, lo, size = pack_vertices(p, n, uv, layer)
            v["z"] = leaf
            entry["lods"].append({"lo": lo, "size": size, "v": blob.add(v), "i": blob.add(idx.astype("<u4"))})
        inst.append(rows[:, :16].copy().view("<f4").reshape(-1, 4, 4)[:, :, :3])
        out.append(entry)
    return out, inst


def export_map(pk, pkg_path, name, geometry, out):
    base = geometry.rstrip("/") + "/"
    with zipfile.ZipFile(pkg_path) as pkg:
        names = set(pkg.namelist())
        space = Space(pkg.read(base + "space.bin"))
        blob = Blob()
        meta = {"terrain": terrain(pkg, base, names, space, blob)}
        g = Image.open(io.BytesIO(pkg.read(base + "global_AM.dds"))).convert("RGB")
        g.thumbnail((4096, 4096))
        meta["ground"] = blob.add(webp(g, 74))
        tex = Textures(pk, blob)
        tex.get("")
        meta["models"], meta["instances"] = models(space, pk, blob, tex)
        meta["textures"] = tex.meta
        water = []
        for t in space.tables("BWWa")[:1]:
            for r in t:
                f = [float(x) for x in r[:6].view("<f4")]
                if all(np.isfinite(f)) and f[3] > f[0] and f[5] > f[2]:
                    water.append([round(x, 2) for x in f])
        meta["water"] = water
    blob.save(out / "mapy" / f"{name}.js", "map:" + name, meta)


# ---------------------------------------------------------------- czołgi

def get(node, name, default=None):
    return next((v for k, v in node if k == name), default) if isinstance(node, list) else default


def nums(v):
    if isinstance(v, str):
        return [float(x) for x in v.split()]
    return list(v) if isinstance(v, list) and v and not isinstance(v[0], tuple) else [0.0, 0.0, 0.0]


def walk(node, name):
    for k, v in node:
        if k == name:
            yield v
        elif isinstance(v, list) and v and isinstance(v[0], tuple):
            yield from walk(v, name)


def limits(node):
    pl = get(node, "pitchLimits")
    a, b = get(pl, "minPitch"), get(pl, "maxPitch")
    if a is None or b is None:
        return None
    return [min(nums(a)[1::2]), max(nums(b)[1::2])]


def export_tank(pk, packed, xml, ids, shared_guns, key, out):
    blob, parts, images, known = Blob(), [], [], {}
    root = packed(xml)

    def texture(name):
        if name not in known:
            im = open_image(pk, name) if name else None
            if im is None:
                im = Image.new("RGB", (8, 8), (96, 98, 84))
            im = im.convert("RGB")
            im.thumbnail((512, 512), Image.BOX)
            images.append(blob.add(webp(im, 80)))
            known[name] = len(images) - 1
        return known[name]

    def part(model, prefer):
        if not isinstance(model, str) or not model:
            return -1
        if model in known:
            return known[model]
        known[model] = -1
        for lod in prefer:
            f = model.replace("/lod0/", f"/lod{lod}/").removesuffix(".model")
            if f + ".primitives_processed" in pk and f + ".visual_processed" in pk:
                break
        else:
            return -1
        d = pk.read(f + ".primitives_processed")
        sec, vis = sections(d), packed(pk.read(f + ".visual_processed"))
        P, N, U, X, groups, base, start = [], [], [], [], [], 0, 0
        for geo in walk(vis, "geometry"):
            vs, ps = (str(get(geo, k, "")).strip() for k in ("vertices", "primitive"))
            if vs not in sec or ps not in sec:
                continue
            pos, nrm, uv = read_vertices(d, sec[vs][0])
            idx, gr = read_indices(d, sec[ps][0])
            for g in (v for k, v in geo if k == "primitiveGroup"):
                gi = get(g, "")
                if not isinstance(gi, int) or gi >= len(gr) or not gr[gi][1]:
                    continue
                mat = get(g, "material", [])
                diffuse = next((get(p, "Texture") for k, p in mat if k == "property" and get(p, "") == "diffuseMap"), "")
                s, n = gr[gi][:2]
                p, nn, u, x = compact(pos, nrm, uv, idx[s:s + n * 3])
                track = {"track_mat_L": 1, "track_mat_R": 2}.get(str(get(mat, "identifier", ""))[:11], 0)
                P.append(p); N.append(nn); U.append(u); X.append(x + base)
                groups.append([start, len(x), texture((diffuse or "").strip()), track])
                base += len(p); start += len(x)
        if not P:
            return -1
        v, lo, size = pack_vertices(np.concatenate(P), np.concatenate(N), np.concatenate(U), 0)
        parts.append({"lo": lo, "size": size, "v": blob.add(v), "i": blob.add(np.concatenate(X).astype("<u4")), "g": groups})
        known[model] = len(parts) - 1
        return known[model]

    undamaged = lambda n: get(get(n, "models", []), "undamaged")
    hull = get(root, "hull", [])
    meta = {"hull": part(undamaged(hull), (1, 0, 2, 3)), "chassis": {}, "turrets": {}}
    tp = get(hull, "turretPositions", [])
    meta["turretPos"] = nums(next((v for k, v in tp if k == "turret"), [0.0, 0.0, 0.0]))
    for k, c in get(root, "chassis", []):
        if k and isinstance(c, list):
            meta["chassis"][ids["chassis"].get(k, k)] = [part(undamaged(c), (2, 1, 3, 0)), nums(get(c, "hullPosition"))]
    for k, t in get(root, "turrets0", []):
        if not k or not isinstance(t, list):
            continue
        guns = {}
        for gk, g in get(t, "guns", []):
            if gk:
                base = shared_guns.get(gk, [])
                guns[ids["guns"].get(gk, gk)] = [part(undamaged(g) or undamaged(base), (1, 0, 2, 3)), limits(g) or limits(base) or [-20, 10]]
        meta["turrets"][ids["turrets"].get(k, k)] = [part(undamaged(t), (1, 0, 2, 3)), nums(get(t, "gunPosition")), guns]
    if meta["hull"] < 0:
        raise ValueError("brak kadłuba")
    meta["parts"], meta["tex"] = parts, images
    blob.save(out / "czolgi" / f"{key.replace(':', '-')}.js", "tank:" + key, meta)
