package main

import (
	"archive/zip"
	"bytes"
	_ "embed"
	"errors"
	"fmt"
	"image"
	"image/draw"
	"image/png"
	"io"
	"os"
	"path/filepath"
	"regexp"
)

// Mod z listą powtórek i paskiem czasu w samej grze. Źródła są w mod/.
//
//go:embed assets/replay_browser.wotmod
var modFile []byte

const modName = "replay_browser_"

var modVersion = func() string {
	z, err := zip.NewReader(bytes.NewReader(modFile), int64(len(modFile)))
	if err != nil {
		return ""
	}
	f, err := z.Open("meta.xml")
	if err != nil {
		return ""
	}
	defer f.Close()
	b, _ := io.ReadAll(f)
	if m := regexp.MustCompile(`<version>([0-9.]+)</version>`).FindSubmatch(b); m != nil {
		return string(m[1])
	}
	return ""
}()

// modFiles zwraca wszystkie zainstalowane pliki moda, także z folderów po starszych wersjach gry.
func modFiles(game string) []string {
	dirs, _ := os.ReadDir(filepath.Join(game, "mods"))
	var out []string
	for _, d := range dirs {
		files, _ := os.ReadDir(filepath.Join(game, "mods", d.Name()))
		for _, f := range files {
			if ok, _ := filepath.Match(modName+"[0-9]*.wotmod", f.Name()); ok {
				out = append(out, filepath.Join(game, "mods", d.Name(), f.Name()))
			}
		}
	}
	return out
}

func (s *setup) modPath() string {
	return filepath.Join(s.Game, "mods", s.Version, modName+modVersion+".wotmod")
}

func (s *setup) killIconPath() string {
	return filepath.Join(s.Game, "res_mods", s.Version, "gui", "replay_browser", "kill.png")
}

// modState: "" = brak, "old" = inna wersja moda albo folder po starej wersji gry, "ok" = gotowy.
func (s *setup) modState() string {
	files := modFiles(s.Game)
	if len(files) == 0 {
		return ""
	}
	b, err := os.ReadFile(s.modPath())
	if err == nil && len(files) == 1 && bytes.Equal(b, modFile) {
		return "ok"
	}
	return "old"
}

func (s *setup) checkModTarget() error {
	if s.Game == "" || !isDir(s.Game) {
		return errors.New("nie znalazłem folderu gry")
	}
	if s.Version == "" {
		return errors.New("nie mogę odczytać wersji gry z pliku version.xml")
	}
	if running("WorldOfTanks.exe") {
		return errors.New("zamknij World of Tanks i spróbuj ponownie")
	}
	return nil
}

func (s *setup) installMod() error {
	if err := s.checkModTarget(); err != nil {
		return err
	}
	old := modFiles(s.Game)
	if err := writeAtomic(s.modPath(), modFile); err != nil {
		return fmt.Errorf("nie mogę zapisać moda: %w", err)
	}
	for _, f := range old {
		if f != s.modPath() {
			if err := os.Remove(f); err != nil {
				return err
			}
		}
	}
	// po aktualizacji gry własna ikona została w folderze starej wersji
	if !isFile(s.killIconPath()) {
		icons, _ := filepath.Glob(filepath.Join(globEscape(s.Game), "res_mods", "*", "gui", "replay_browser", "kill.png"))
		if len(icons) > 0 {
			if b, err := os.ReadFile(icons[len(icons)-1]); err == nil {
				return writeAtomic(s.killIconPath(), b)
			}
		}
	}
	return nil
}

// uninstallMod usuwa tylko pliki tego moda. Innych modów nie rusza.
func (s *setup) uninstallMod() error {
	if err := s.checkModTarget(); err != nil {
		return err
	}
	for _, f := range modFiles(s.Game) {
		if err := os.Remove(f); err != nil {
			return err
		}
	}
	icons, _ := filepath.Glob(filepath.Join(globEscape(s.Game), "res_mods", "*", "gui", "replay_browser", "kill.png"))
	for _, f := range icons {
		if err := os.Remove(f); err != nil {
			return err
		}
		os.Remove(filepath.Dir(f)) // tylko gdy pusty
		os.Remove(filepath.Dir(filepath.Dir(f)))
	}
	configs := filepath.Join(s.Game, "mods", "configs")
	os.Remove(filepath.Join(configs, "replay_browser.json"))
	os.Remove(filepath.Join(configs, "replay_browser_next.json"))
	hits, _ := filepath.Glob(filepath.Join(globEscape(configs), "replay_browser_hits", "*.json"))
	for _, f := range hits {
		os.Remove(f)
	}
	os.Remove(filepath.Join(configs, "replay_browser_hits"))
	os.Remove(configs)
	return nil
}

// setKillIcon podmienia ikonę zniszczenia na osi czasu na obrazek użytkownika.
func (s *setup) setKillIcon(path string) error {
	if err := s.checkModTarget(); err != nil {
		return err
	}
	f, err := os.Open(path)
	if err != nil {
		return err
	}
	defer f.Close()
	c, err := png.DecodeConfig(f)
	if err != nil {
		return errors.New("to nie jest obrazek PNG")
	}
	if c.Width > 1024 || c.Height > 1024 {
		return errors.New("obrazek jest za duży, maksymalnie 1024x1024")
	}
	f.Seek(0, io.SeekStart)
	img, err := png.Decode(f)
	if err != nil {
		return fmt.Errorf("nie mogę odczytać obrazka: %w", err)
	}
	// gra rozciąga ikonę do kwadratu, więc dokładamy przezroczyste brzegi
	b := img.Bounds()
	n := max(b.Dx(), b.Dy())
	square := image.NewNRGBA(image.Rect(0, 0, n, n))
	at := image.Pt((n-b.Dx())/2, (n-b.Dy())/2)
	draw.Draw(square, image.Rectangle{Min: at, Max: at.Add(b.Size())}, img, b.Min, draw.Src)
	var out bytes.Buffer
	if err := png.Encode(&out, square); err != nil {
		return err
	}
	return writeAtomic(s.killIconPath(), out.Bytes())
}

func globEscape(p string) string {
	return regexp.MustCompile(`[\\*?\[]`).ReplaceAllString(p, `\$0`)
}

func writeAtomic(path string, b []byte) error {
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return err
	}
	tmp := path + ".tmp"
	if err := os.WriteFile(tmp, b, 0o644); err != nil {
		os.Remove(tmp)
		return err
	}
	return os.Rename(tmp, path)
}
