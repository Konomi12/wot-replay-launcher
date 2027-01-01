package main

import (
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestSetupInfo(t *testing.T) {
	u, size, err := setupInfo([]byte(`{"versions":[
		{"is_visible":true,"created_at":"2026-12-01","download_url":"https://modp.wgcdn.co/a.exe","version_file_size":1},
		{"is_visible":true,"created_at":"2026-12-17","download_url":"https://modp.wgcdn.co/b.exe","version_file_size":2},
		{"is_visible":false,"created_at":"2026-12-30","download_url":"https://modp.wgcdn.co/c.exe","version_file_size":3},
		{"is_visible":true,"created_at":"2026-12-31","download_url":"https://modp.wgcdn.co/d.zip","version_file_size":4}]}`))
	if err != nil || u != "https://modp.wgcdn.co/b.exe" || size != 2 {
		t.Error(u, size, err)
	}
	for _, s := range []string{`{}`, `<h1>Not Found</h1>`} {
		if _, _, err := setupInfo([]byte(s)); err == nil {
			t.Error("przyjęto", s)
		}
	}
}

func TestOfficial(t *testing.T) {
	for s, want := range map[string]bool{
		"https://wgmods.net/api": true, "https://modp.wgcdn.co/x.exe": true, "http://modp.wgcdn.co/x.exe": false,
		"https://evilwgcdn.co/x.exe": false, "https://wgcdn.co.evil.com/x.exe": false, "https://wgmods.net@evil.com/x.exe": false,
	} {
		u, err := url.Parse(s)
		if err != nil || official(u) != want {
			t.Error(s, err)
		}
	}
}

func TestAslainCommand(t *testing.T) {
	s := &setup{Game: "/g", Prefix: "/p", Proton: "/proton"}
	cmd := s.proton("", `C:\x.exe`)
	check(t, "polecenie", strings.Join(cmd.Args, " "), `/proton/proton run C:\x.exe`)
	if !strings.Contains(strings.Join(cmd.Env, "\n")+"\n", "STEAM_COMPAT_MOUNTS=/g\n") {
		t.Error("zły zestaw folderów dla kontenera")
	}
	s.Flatpak = true
	if a := strings.Join(s.proton("", "x").Args, " "); strings.Contains(a, "--filesystem") {
		t.Error(a)
	}
}

func TestKeepMod(t *testing.T) {
	_, disk := fakeHome(t)
	game := putGame(t, disk, "eu")
	s := &setup{Game: game, Version: gameVersion(game)}
	wipe := func() {
		os.RemoveAll(filepath.Join(game, "mods", s.Version))
		os.RemoveAll(filepath.Join(game, "res_mods", s.Version))
	}
	restore := s.keepMod()
	if err := restore(); err != nil || s.modState() != "" {
		t.Error("zainstalowano mod, którego nie było", err)
	}
	if err := s.installMod(); err != nil {
		t.Fatal(err)
	}
	put(t, s.killIconPath(), "ikona")
	restore = s.keepMod()
	wipe()
	if err := restore(); err != nil {
		t.Fatal(err)
	}
	check(t, "mod po czystej instalacji", s.modState(), "ok")
	if b, _ := os.ReadFile(s.killIconPath()); string(b) != "ikona" {
		t.Error("nie wróciła ikona")
	}
}
