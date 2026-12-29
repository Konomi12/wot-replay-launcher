package main

import (
	"image"
	"image/png"
	"os"
	"path/filepath"
	"testing"
)

func TestMod(t *testing.T) {
	_, disk := fakeHome(t)
	game := putGame(t, disk+" [x]", "eu")
	s := &setup{Game: game, Version: gameVersion(game)}
	if modVersion == "" || s.Version != "2.4.2.2" {
		t.Fatalf("wersje: mod %q, gra %q", modVersion, s.Version)
	}
	other := filepath.Join(game, "mods/2.4.2.2/inny.wotmod")
	stale := filepath.Join(game, "mods/2.4.1.0/replay_browser_1.0.0.wotmod")
	put(t, other, "x")
	put(t, stale, "x")
	put(t, filepath.Join(game, "mods/configs/inny.json"), "x")
	check(t, "po aktualizacji gry", s.modState(), "old")
	if err := s.installMod(); err != nil {
		t.Fatal(err)
	}
	check(t, "zainstalowany", s.modState(), "ok")
	if isFile(stale) {
		t.Error("został stary mod")
	}

	icon := filepath.Join(t.TempDir(), "i.png")
	f, _ := os.Create(icon)
	png.Encode(f, image.NewNRGBA(image.Rect(0, 0, 20, 30)))
	f.Close()
	if err := s.setKillIcon(icon); err != nil {
		t.Fatal(err)
	}
	f, _ = os.Open(s.killIconPath())
	c, err := png.DecodeConfig(f)
	f.Close()
	if err != nil || c.Width != 30 || c.Height != 30 {
		t.Error("ikona", c, err)
	}
	if s.setKillIcon(other) == nil {
		t.Error("przyjęto plik, który nie jest PNG")
	}
	// nowa wersja gry: ikona przechodzi razem z modem
	s.Version = "2.5.0.0"
	check(t, "nowa wersja gry", s.modState(), "old")
	if err := s.installMod(); err != nil || s.modState() != "ok" || !isFile(s.killIconPath()) {
		t.Error("aktualizacja", err, s.modState())
	}

	put(t, filepath.Join(game, "mods/configs/replay_browser.json"), "{}")
	put(t, filepath.Join(game, "mods/configs/replay_browser_hits/a.json"), "{}")
	if err := s.uninstallMod(); err != nil {
		t.Fatal(err)
	}
	check(t, "usunięty", s.modState(), "")
	for _, p := range []string{other, filepath.Join(game, "mods/configs/inny.json")} {
		if !isFile(p) {
			t.Error("usunięto cudzy plik", p)
		}
	}
	for _, p := range []string{s.killIconPath(), filepath.Join(game, "mods/configs/replay_browser.json")} {
		if isFile(p) {
			t.Error("został", p)
		}
	}
	if isDir(filepath.Join(game, "mods/configs/replay_browser_hits")) {
		t.Error("został folder z trafieniami")
	}
}
