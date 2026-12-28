package main

import (
	"errors"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"time"
)

const (
	wotAppID     = "1407200"
	flatpakSteam = "com.valvesoftware.Steam"
)

// setup to komplet informacji potrzebnych do uruchomienia gry.
type setup struct {
	Steam     string   // katalog klienta Steam
	Flatpak   bool     // Steam z Flatpaka
	Libraries []string // katalogi "steamapps" wszystkich bibliotek
	Install   string   // katalog instalacji widziany przez Steama (…/common/World of Tanks)
	Game      string   // katalog z win64/WorldOfTanks.exe (np. …/World of Tanks/eu)
	Prefix    string   // compatdata/<appid>, czyli katalog zawierający pfx/
	Proton    string   // katalog Protona
	Runtime   string   // Steam Linux Runtime wymagany przez Protona; "" = bez kontenera
	Version   string   // wersja gry
}

func (s *setup) exe() string     { return filepath.Join(s.Game, "win64", "WorldOfTanks.exe") }
func (s *setup) replays() string { return filepath.Join(s.Game, "replays") }

func isFile(p string) bool { st, err := os.Stat(p); return err == nil && !st.IsDir() }
func isDir(p string) bool  { st, err := os.Stat(p); return err == nil && st.IsDir() }

func realPath(p string) string {
	if r, err := filepath.EvalSymlinks(p); err == nil {
		return r
	}
	return filepath.Clean(p)
}

func addUnique(list []string, p string) []string {
	p = realPath(p)
	for _, x := range list {
		if x == p {
			return list
		}
	}
	return append(list, p)
}

// inside mówi, czy p leży w katalogu dir (lub nim jest).
func inside(p, dir string) bool {
	rel, err := filepath.Rel(dir, p)
	return err == nil && rel != ".." && !strings.HasPrefix(rel, "../")
}

func flatpakRoot() string { return filepath.Join(home(), ".var/app", flatpakSteam) }

// steamRoots zwraca wszystkie instalacje klienta Steam na tym koncie.
func steamRoots() []string {
	var out []string
	for _, p := range []string{
		".local/share/Steam", ".steam/root", ".steam/steam", ".steam/debian-installation",
		".var/app/" + flatpakSteam + "/.local/share/Steam",
		".var/app/" + flatpakSteam + "/data/Steam",
		"snap/steam/common/.local/share/Steam",
	} {
		if p = filepath.Join(home(), p); isDir(filepath.Join(p, "steamapps")) {
			out = addUnique(out, p)
		}
	}
	return out
}

// fixPath tłumaczy ścieżki zapisane przez Steama z Flatpaka, który widzi
// własny ~/.local/share/Steam, na ścieżki prawdziwe.
func fixPath(steam, p string) string {
	inner := filepath.Join(home(), ".local/share/Steam")
	if inside(steam, flatpakRoot()) && inside(p, inner) {
		rel, _ := filepath.Rel(inner, p)
		return filepath.Join(steam, rel)
	}
	return p
}

func libraries(steam string) []string {
	out := []string{realPath(filepath.Join(steam, "steamapps"))}
	for _, f := range []string{"steamapps/libraryfolders.vdf", "config/libraryfolders.vdf"} {
		root := readVDF(filepath.Join(steam, f)).get("libraryfolders")
		for _, k := range root.keys {
			n := root.get(k)
			p := n.get("path").val
			if p == "" {
				p = n.val // stary format: "1" "/sciezka"
			}
			if !filepath.IsAbs(p) {
				continue
			}
			if p = filepath.Join(fixPath(steam, p), "steamapps"); isDir(p) {
				out = addUnique(out, p)
			}
		}
	}
	return out
}

// appDir zwraca katalog instalacji aplikacji o danym appid.
func appDir(libs []string, appid string) string {
	for _, l := range libs {
		if d := readVDF(filepath.Join(l, "appmanifest_"+appid+".acf")).get("AppState", "installdir").val; d != "" {
			if p := filepath.Join(l, "common", d); isDir(p) {
				return p
			}
		}
	}
	return ""
}

// gameRoots szuka win64/WorldOfTanks.exe w katalogu lub poziom niżej. Wersja
// ze Steama trzyma każdy region osobno (eu, na, asia). Najpierw ostatnio używany.
func gameRoots(dir string) []string {
	var out []string
	if isFile(filepath.Join(dir, "win64", "WorldOfTanks.exe")) {
		out = append(out, dir)
	}
	ents, _ := os.ReadDir(dir)
	for _, e := range ents {
		if p := filepath.Join(dir, e.Name()); isFile(filepath.Join(p, "win64", "WorldOfTanks.exe")) {
			out = append(out, p)
		}
	}
	used := func(p string) (t time.Time) {
		if st, err := os.Stat(filepath.Join(p, "game.log")); err == nil {
			t = st.ModTime()
		}
		return
	}
	sort.SliceStable(out, func(i, j int) bool { return used(out[i]).After(used(out[j])) })
	return out
}

func gameVersion(game string) string {
	b, _ := os.ReadFile(filepath.Join(game, "version.xml"))
	m := regexp.MustCompile(`<version>[^<]*</version>`).Find(b)
	return versionRe.FindString(string(m))
}

// findPrefix wybiera ostatnio używany prefix gry. Nie musi leżeć w tej samej
// bibliotece co gra: dla dysków exFAT/NTFS Steam zakłada go w głównej.
func findPrefix(libs []string) string {
	best, bestT := "", time.Time{}
	for _, l := range libs {
		p := filepath.Join(l, "compatdata", wotAppID)
		if !isDir(filepath.Join(p, "pfx")) {
			continue
		}
		var t time.Time
		if st, err := os.Stat(filepath.Join(p, "pfx.lock")); err == nil {
			t = st.ModTime()
		}
		if best == "" || t.After(bestT) {
			best, bestT = p, t
		}
	}
	return best
}

func isProton(dir string) bool { return dir != "" && isFile(filepath.Join(dir, "proton")) }

// customTools zwraca zainstalowane ręcznie narzędzia: nazwa wewnętrzna -> katalog.
func customTools(steam string) map[string]string {
	out := map[string]string{}
	for _, base := range []string{
		filepath.Join(steam, "compatibilitytools.d"),
		"/usr/share/steam/compatibilitytools.d",
		"/usr/local/share/steam/compatibilitytools.d",
	} {
		dirs, _ := filepath.Glob(filepath.Join(base, "*"))
		for _, d := range dirs {
			if !isProton(d) {
				continue
			}
			out[filepath.Base(d)] = d
			tools := readVDF(filepath.Join(d, "compatibilitytool.vdf")).get("compatibilitytools", "compat_tools")
			for _, k := range tools.keys {
				out[k] = d
			}
		}
	}
	return out
}

func officialProtons(libs []string) []string {
	var out []string
	for _, l := range libs {
		dirs, _ := filepath.Glob(filepath.Join(l, "common", "Proton*"))
		for _, d := range dirs {
			if isProton(d) {
				out = addUnique(out, d)
			}
		}
	}
	sort.SliceStable(out, func(i, j int) bool { return protonRank(out[i]) > protonRank(out[j]) })
	return out
}

// protonRank: Experimental najwyżej, dalej numerami wersji w dół.
func protonRank(dir string) float64 {
	n := filepath.Base(dir)
	if strings.Contains(n, "Experimental") {
		return 1e6
	}
	f, _ := strconv.ParseFloat(regexp.MustCompile(`\d+(\.\d+)?`).FindString(n), 64)
	return f
}

// protonByName rozwiązuje nazwę z CompatToolMapping ("proton_experimental",
// "proton_9", "GE-Proton10-1") na katalog.
func protonByName(steam string, libs []string, name string) string {
	if name == "" {
		return ""
	}
	if d := customTools(steam)[name]; d != "" {
		return d
	}
	want, ok := strings.CutPrefix(name, "proton_")
	if !ok {
		return ""
	}
	for _, d := range officialProtons(libs) {
		n := strings.TrimLeft(strings.ToLower(strings.TrimPrefix(filepath.Base(d), "Proton")), " -")
		// "9.0 (Beta)" pasuje do "9"; stare nazwy to "513" -> "5.13", "63" -> "6.3".
		num, _, _ := strings.Cut(n, " ")
		major, _, _ := strings.Cut(num, ".")
		if n == want || major == want || strings.ReplaceAll(num, ".", "") == want {
			return d
		}
	}
	return ""
}

// protonFromPrefix odczytuje, który Proton ostatnio obsługiwał prefix. To
// najbezpieczniejszy wybór: inna wersja mogłaby prefix przerobić.
func protonFromPrefix(steam, prefix string) string {
	b, _ := os.ReadFile(filepath.Join(prefix, "config_info"))
	for _, line := range strings.Split(string(b), "\n") {
		for _, mid := range []string{"/files/", "/dist/"} {
			if i := strings.Index(line, mid); i > 0 && line[0] == '/' {
				if d := fixPath(steam, line[:i]); isProton(d) {
					return d
				}
			}
		}
	}
	return ""
}

func findProton(steam string, libs []string, prefix string) string {
	if d := protonFromPrefix(steam, prefix); d != "" {
		return d
	}
	m := readVDF(filepath.Join(steam, "config/config.vdf")).
		get("InstallConfigStore", "Software", "Valve", "Steam", "CompatToolMapping")
	for _, id := range []string{wotAppID, "0"} {
		if d := protonByName(steam, libs, m.get(id, "name").val); d != "" {
			return d
		}
	}
	if p := officialProtons(libs); len(p) > 0 {
		return p[0]
	}
	for _, d := range customTools(steam) {
		return d
	}
	return ""
}

// findRuntime zwraca kontener, którego wymaga dany Proton. Tak samo uruchamia go
// Steam, dzięki czemu nie zależymy od bibliotek z dystrybucji.
func findRuntime(libs []string, proton string) string {
	id := readVDF(filepath.Join(proton, "toolmanifest.vdf")).get("manifest", "require_tool_appid").val
	if id == "" {
		return ""
	}
	if d := appDir(libs, id); d != "" && isFile(filepath.Join(d, "_v2-entry-point")) {
		return d
	}
	return ""
}

var (
	errNoGame   = errors.New("nie znalazłem World of Tanks")
	errNoPrefix = errors.New("nie znalazłem prefixu Protona dla World of Tanks")
	errNoProton = errors.New("nie znalazłem Protona")
)

// detect składa setup; ręczne ustawienia mają pierwszeństwo przed wykrywaniem.
func detect(cfg config) (*setup, error) {
	roots := steamRoots()
	var s *setup
	for _, r := range roots {
		libs := libraries(r)
		cand := &setup{Steam: r, Flatpak: inside(r, flatpakRoot()), Libraries: libs}
		if d := appDir(libs, wotAppID); d != "" {
			if g := gameRoots(d); len(g) > 0 {
				cand.Install, cand.Game = d, g[0]
				s = cand
				break
			}
		}
		if s == nil {
			s = cand
		}
	}
	if s == nil {
		s = &setup{Steam: filepath.Join(home(), ".local/share/Steam")}
	}
	if cfg.Game != "" {
		if g := gameRoots(cfg.Game); len(g) > 0 {
			s.Game = g[0]
			if s.Install == "" || !inside(s.Game, s.Install) {
				s.Install = s.Game
			}
		}
	}
	if s.Game == "" {
		return s, errNoGame
	}
	s.Version = gameVersion(s.Game)

	switch i := strings.Index(s.Game, "/pfx/drive_c/"); {
	case cfg.Prefix != "":
		s.Prefix = cfg.Prefix
	case i > 0: // gra zainstalowana wewnątrz prefixu (poza Steamem)
		s.Prefix = s.Game[:i]
	default:
		s.Prefix = findPrefix(s.Libraries)
	}
	if !isDir(filepath.Join(s.Prefix, "pfx")) {
		return s, errNoPrefix
	}
	if s.Proton = cfg.Proton; !isProton(s.Proton) {
		s.Proton = findProton(s.Steam, s.Libraries, s.Prefix)
	}
	if s.Proton == "" {
		return s, errNoProton
	}
	if !cfg.NoContainer {
		s.Runtime = findRuntime(s.Libraries, s.Proton)
	}
	return s, nil
}

func allProtons(s *setup) (out []string) {
	for _, d := range officialProtons(s.Libraries) {
		out = addUnique(out, d)
	}
	var custom []string
	for _, d := range customTools(s.Steam) {
		custom = addUnique(custom, d)
	}
	sort.Strings(custom)
	return append(out, custom...)
}

// hint podpowiada, co zrobić, gdy detect czegoś nie znajdzie.
func hint(err error) string {
	switch err {
	case errNoGame:
		return "Jeśli gra jest na innym dysku, sprawdź, czy jest podłączony. Możesz też podać folder gry w Ustawieniach."
	case errNoPrefix:
		return "Uruchom World of Tanks raz przez Steama, żeby go utworzył, albo podaj folder w Ustawieniach."
	case errNoProton:
		return "Zainstaluj Protona w Steamie (Biblioteka > Narzędzia)."
	}
	return ""
}
