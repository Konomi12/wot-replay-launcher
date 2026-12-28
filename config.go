package main

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
)

const appID = "wot-replay-launcher"

// config trzyma wyłącznie ręczne nadpisania. Puste pole = wykryj automatycznie.
type config struct {
	Game        string `json:"game,omitempty"`
	Prefix      string `json:"prefix,omitempty"`
	Proton      string `json:"proton,omitempty"`
	NoContainer bool   `json:"no_container,omitempty"`
}

func home() string { h, _ := os.UserHomeDir(); return h }

func xdg(env, def string) string {
	if d := os.Getenv(env); filepath.IsAbs(d) {
		return d
	}
	return filepath.Join(home(), def)
}

func cacheDir() string { return filepath.Join(xdg("XDG_CACHE_HOME", ".cache"), appID) }
func dataHome() string { return xdg("XDG_DATA_HOME", ".local/share") }
func configPath() string {
	return filepath.Join(xdg("XDG_CONFIG_HOME", ".config"), appID, "config.json")
}

func loadConfig() (c config) {
	if b, err := os.ReadFile(configPath()); err == nil {
		json.Unmarshal(b, &c)
	}
	return
}

// normalize sprawdza ręcznie podane foldery.
func (c *config) normalize() error {
	for _, p := range []*string{&c.Game, &c.Prefix, &c.Proton} {
		if *p = strings.TrimSpace(*p); *p == "" {
			continue
		}
		if !filepath.IsAbs(*p) {
			return fmt.Errorf("podaj pełną ścieżkę: %s", *p)
		}
		*p = filepath.Clean(*p)
	}
	if c.Game != "" && len(gameRoots(c.Game)) == 0 {
		return fmt.Errorf("w tym folderze nie ma win64/WorldOfTanks.exe: %s", c.Game)
	}
	if filepath.Base(c.Prefix) == "pfx" {
		c.Prefix = filepath.Dir(c.Prefix)
	}
	if c.Prefix != "" && !isDir(filepath.Join(c.Prefix, "pfx")) {
		return fmt.Errorf("to nie jest prefix Protona, brakuje w nim folderu pfx: %s", c.Prefix)
	}
	if c.Proton != "" && !isProton(c.Proton) {
		return fmt.Errorf("w tym folderze nie ma Protona: %s", c.Proton)
	}
	return nil
}

func (c config) save() error {
	b, _ := json.MarshalIndent(c, "", "  ")
	if err := os.MkdirAll(filepath.Dir(configPath()), 0o755); err != nil {
		return err
	}
	return os.WriteFile(configPath(), b, 0o644)
}
