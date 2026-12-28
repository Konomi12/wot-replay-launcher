package main

import (
	"archive/zip"
	"encoding/binary"
	"io"
	"os"
	"path/filepath"
	"strings"
	"sync"
)

// gameAssets czyta obrazki i nazwy czołgów z plików zainstalowanej gry, więc
// są zawsze aktualne i nie trzeba ich rozprowadzać z programem.
type gameAssets struct {
	game  string
	once  sync.Once
	files map[string]*zip.File // ścieżka małymi literami -> plik w paczce .pkg (zwykły ZIP)
	mu    sync.Mutex
	names map[string]map[string]string // nacja -> tłumaczenia
}

func (a *gameAssets) index() {
	a.files = map[string]*zip.File{}
	pkgs, _ := filepath.Glob(filepath.Join(a.game, "res/packages/gui*.pkg"))
	for _, p := range pkgs {
		z, err := zip.OpenReader(p) // otwarte do końca pracy programu
		if err != nil {
			continue
		}
		for _, f := range z.File {
			if n := strings.ToLower(f.Name); strings.HasPrefix(n, "gui/maps/") && strings.HasSuffix(n, ".png") {
				a.files[n] = f
			}
		}
	}
}

// image zwraca pierwszy istniejący obrazek z listy.
func (a *gameAssets) image(names ...string) []byte {
	a.once.Do(a.index)
	for _, n := range names {
		f := a.files[strings.ToLower(n)]
		if f == nil || f.UncompressedSize64 > 8<<20 {
			continue
		}
		r, err := f.Open()
		if err != nil {
			continue
		}
		b, err := io.ReadAll(r)
		r.Close()
		if err == nil {
			return b
		}
	}
	return nil
}

// tankImage przyjmuje pełny identyfikator, np. "ussr-R45_IS-7".
func (a *gameAssets) tankImage(vehicle string) []byte {
	_, id, _ := strings.Cut(vehicle, "-")
	return a.image(
		"gui/maps/shop/vehicles/360x270/"+id+".png",
		"gui/maps/icons/vehicle/420x307/"+id+".png",
		"gui/maps/icons/vehicle/"+vehicle+".png",
	)
}

func (a *gameAssets) mapImage(name string) []byte {
	return a.image(
		"gui/maps/icons/map/small/"+name+".png",
		"gui/maps/icons/map/battleloading/"+name+".png",
		"gui/maps/icons/map/"+name+".png",
	)
}

// tankTitle zwraca nazwę czołgu w języku gry, a gdy jej nie ma, nazwę z pliku.
func (a *gameAssets) tankTitle(vehicle string) string {
	nation, id, _ := strings.Cut(vehicle, "-")
	if nation == "uk" {
		nation = "gb" // tak nazywają się pliki tłumaczeń
	}
	if strings.ContainsAny(nation, "/.") {
		return tankName(vehicle)
	}
	a.mu.Lock()
	defer a.mu.Unlock()
	tr, ok := a.names[nation]
	if !ok {
		tr = readMO(filepath.Join(a.game, "res/text/lc_messages", nation+"_vehicles.mo"))
		if a.names == nil {
			a.names = map[string]map[string]string{}
		}
		a.names[nation] = tr
	}
	if t := strings.TrimSpace(tr[id]); t != "" && !strings.HasPrefix(t, "?") {
		return t
	}
	return tankName(vehicle)
}

// readMO czyta skompilowane tłumaczenia gettext.
func readMO(path string) map[string]string {
	out := map[string]string{}
	b, err := os.ReadFile(path)
	if err != nil || len(b) < 20 || binary.LittleEndian.Uint32(b) != 0x950412de {
		return out
	}
	u := func(off uint64) uint64 {
		if off+4 > uint64(len(b)) {
			return 0
		}
		return uint64(binary.LittleEndian.Uint32(b[off:]))
	}
	str := func(entry uint64) string {
		n, off := u(entry), u(entry+4)
		if off+n > uint64(len(b)) {
			return ""
		}
		return string(b[off : off+n])
	}
	count, ids, strs := u(8), u(12), u(16)
	if count > uint64(len(b))/8 {
		return out
	}
	for i := uint64(0); i < count; i++ {
		if k := str(ids + 8*i); k != "" {
			out[k] = str(strs + 8*i)
		}
	}
	return out
}
