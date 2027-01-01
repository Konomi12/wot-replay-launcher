package main

import (
	"bytes"
	"encoding/binary"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func put(t *testing.T, path, data string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(data), 0o755); err != nil {
		t.Fatal(err)
	}
}

func fakeHome(t *testing.T) (home, disk string) {
	real := running
	running = func(string) bool { return false } // gra włączona obok nie psuje testów
	t.Cleanup(func() { running = real })
	base := realPath(t.TempDir())
	home, disk = filepath.Join(base, "home"), filepath.Join(base, "mnt/dysk 2/SteamLibrary")
	t.Setenv("HOME", home)
	for _, k := range []string{"XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"} {
		t.Setenv(k, "")
	}
	return
}

func putGame(t *testing.T, lib, sub string) string {
	put(t, filepath.Join(lib, "steamapps/appmanifest_1407200.acf"), `"AppState" { "appid" "1407200" "installdir" "World of Tanks" }`)
	g := filepath.Join(lib, "steamapps/common/World of Tanks", sub)
	put(t, filepath.Join(g, "win64/WorldOfTanks.exe"), "")
	put(t, filepath.Join(g, "version.xml"), "<version.xml>\n<version> v.2.4.2.2 #1018 </version>\n</version.xml>")
	return g
}

func putProton(t *testing.T, dir string) string {
	put(t, filepath.Join(dir, "proton"), "")
	put(t, filepath.Join(dir, "toolmanifest.vdf"), `"manifest" { "require_tool_appid" "4183110" }`)
	return dir
}

func check(t *testing.T, name, got, want string) {
	t.Helper()
	if got != want {
		t.Errorf("%s:\n  jest   %q\n  ma być %q", name, got, want)
	}
}

// Układ z polecenia kolegi: gra, prefix i Proton na drugim dysku.
func TestAllOnSecondDisk(t *testing.T) {
	home, disk := fakeHome(t)
	steam := filepath.Join(home, ".local/share/Steam")
	put(t, filepath.Join(steam, "steamapps/libraryfolders.vdf"),
		`"libraryfolders" { "0" { "path" "`+steam+`" } "1" { "path" "`+disk+`" "apps" { "1407200" "1" } } }`)
	put(t, filepath.Join(steam, "config/config.vdf"), `"InstallConfigStore" { "Software" { "Valve" { "Steam" {
		"CompatToolMapping" { "0" { "name" "proton_9" } "1407200" { "name" "proton_experimental" } } } } } }`)
	game := putGame(t, disk, "")
	exp := putProton(t, filepath.Join(disk, "steamapps/common/Proton - Experimental"))
	putProton(t, filepath.Join(disk, "steamapps/common/Proton 9.0 (Beta)"))
	os.MkdirAll(filepath.Join(disk, "steamapps/compatdata/1407200/pfx"), 0o755)

	s, err := detect(config{})
	if err != nil {
		t.Fatal(err)
	}
	check(t, "gra", s.Game, game)
	check(t, "wersja", s.Version, "2.4.2.2")
	check(t, "prefix", s.Prefix, filepath.Join(disk, "steamapps/compatdata/1407200"))
	check(t, "proton", s.Proton, exp)
	check(t, "bez runtime", s.Runtime, "")
	check(t, "proton_9", protonByName(s.Steam, s.Libraries, "proton_9"), filepath.Join(disk, "steamapps/common/Proton 9.0 (Beta)"))

	rt := filepath.Join(steam, "steamapps/common/SteamLinuxRuntime_4")
	put(t, filepath.Join(rt, "_v2-entry-point"), "")
	put(t, filepath.Join(steam, "steamapps/appmanifest_4183110.acf"), `"AppState" { "installdir" "SteamLinuxRuntime_4" }`)
	s, _ = detect(config{})
	check(t, "runtime", s.Runtime, rt)
	s, _ = detect(config{NoContainer: true})
	check(t, "runtime wyłączony", s.Runtime, "")
}

// Prefix pamięta Protona, który go obsługiwał, i ma pierwszeństwo.
func TestProtonFromPrefixWins(t *testing.T) {
	home, _ := fakeHome(t)
	steam := filepath.Join(home, ".steam/debian-installation")
	putGame(t, steam, "eu")
	putProton(t, filepath.Join(steam, "steamapps/common/Proton - Experimental"))
	ge := putProton(t, filepath.Join(steam, "compatibilitytools.d/GE-Proton10-1"))
	pfx := filepath.Join(steam, "steamapps/compatdata/1407200")
	os.MkdirAll(filepath.Join(pfx, "pfx"), 0o755)
	put(t, filepath.Join(pfx, "config_info"), "10-1\n"+ge+"/files/share/fonts/\n")
	s, err := detect(config{})
	if err != nil {
		t.Fatal(err)
	}
	check(t, "proton", s.Proton, ge)
	check(t, "gra", filepath.Base(s.Game), "eu")
}

func TestFlatpak(t *testing.T) {
	home, _ := fakeHome(t)
	steam := filepath.Join(home, ".var/app/com.valvesoftware.Steam/.local/share/Steam")
	inner := filepath.Join(home, ".local/share/Steam")
	put(t, filepath.Join(steam, "steamapps/libraryfolders.vdf"), `"libraryfolders" { "0" { "path" "`+inner+`" } }`)
	putGame(t, steam, "eu")
	p := putProton(t, filepath.Join(steam, "steamapps/common/Proton - Experimental"))
	pfx := filepath.Join(steam, "steamapps/compatdata/1407200")
	os.MkdirAll(filepath.Join(pfx, "pfx"), 0o755)
	put(t, filepath.Join(pfx, "config_info"), "x\n"+inner+"/steamapps/common/Proton - Experimental/files/lib/\n")
	s, err := detect(config{})
	if err != nil {
		t.Fatal(err)
	}
	check(t, "proton", s.Proton, p)
	if !s.Flatpak || s.command("/tmp/a.wotreplay").Args[0] != "flatpak" {
		t.Error("nie uruchamia przez flatpak")
	}
}

func TestMissingPieces(t *testing.T) {
	home, disk := fakeHome(t)
	if _, err := detect(config{}); err != errNoGame {
		t.Errorf("bez Steama: %v", err)
	}
	steam := filepath.Join(home, ".local/share/Steam")
	os.MkdirAll(filepath.Join(steam, "steamapps"), 0o755)
	if _, err := detect(config{}); err != errNoGame {
		t.Errorf("bez gry: %v", err)
	}
	game := filepath.Join(disk, "pfx/drive_c/Games/World_of_Tanks_EU")
	put(t, filepath.Join(game, "win64/WorldOfTanks.exe"), "")
	s, err := detect(config{Game: game})
	if err != errNoProton {
		t.Errorf("bez Protona: %v", err)
	}
	check(t, "prefix z gry", s.Prefix, disk)
	putGame(t, steam, "eu")
	if _, err := detect(config{}); err != errNoPrefix {
		t.Errorf("bez prefixu: %v", err)
	}
}

func replayBytes(js string) string {
	var b bytes.Buffer
	binary.Write(&b, binary.LittleEndian, []uint32{replayMagic, 1, uint32(len(js))})
	return b.String() + js
}

func TestReplays(t *testing.T) {
	d := t.TempDir()
	put(t, d+"/a.wotreplay", replayBytes(`{"dateTime":"26.12.2026 00:18:25","mapDisplayName":"Lodowiec","playerVehicle":"ussr-R45_IS-7","playerName":"x","clientVersionFromXml":"World of Tanks v.2.4.2.2 #1018"}`))
	put(t, d+"/b.WOTREPLAY", replayBytes(`{"dateTime":"27.12.2026 00:18:25","playerVehicle":"czech-Cz14_Skoda_T-56"}`))
	put(t, d+"/temp.wotreplay", "")
	put(t, d+"/huge.wotreplay", replayBytes(`{}`)[:8]+"\xff\xff\xff\xff")
	put(t, d+"/junk.wotreplay", strings.Repeat("junk", 10))
	l := newServer(&ui{}).replays(d)
	if len(l) != 2 {
		t.Fatalf("odczytano %d powtórek, miały być 2", len(l))
	}
	check(t, "najnowsza pierwsza", tankName(l[0].Vehicle), "Skoda T-56")
	check(t, "czołg", tankName(l[1].Vehicle), "IS-7")
	check(t, "wersja", l[1].Version, "2.4.2.2")
	if !samePatch("2.4.2.0", "2.4.2.2") || samePatch("2.4.1.0", "2.4.2.0") {
		t.Error("samePatch")
	}
}

func TestTankTitle(t *testing.T) {
	d := t.TempDir()
	key, val := "GB63_TOG_II", "TOG II*"
	var b bytes.Buffer
	binary.Write(&b, binary.LittleEndian, []uint32{0x950412de, 0, 1, 28, 36, 0, 0,
		uint32(len(key)), 44, uint32(len(val)), 44 + uint32(len(key))})
	b.WriteString(key + val)
	put(t, d+"/res/text/lc_messages/gb_vehicles.mo", b.String())
	put(t, d+"/res/text/lc_messages/ussr_vehicles.mo", b.String()[:30])
	a := &gameAssets{game: d}
	check(t, "z tłumaczeń", a.tankTitle("uk-GB63_TOG_II"), "TOG II*")
	check(t, "uszkodzony plik", a.tankTitle("ussr-R45_IS-7"), "IS-7")
	check(t, "brak pliku", a.tankTitle("germany-G04_PzVI_Tiger_I"), "PzVI Tiger I")
	if a.tankImage("ussr-R45_IS-7") != nil {
		t.Error("obrazek z niczego")
	}
}

func TestDesktopExec(t *testing.T) {
	fakeHome(t)
	put(t, filepath.Join(dataHome(), "applications/b.desktop"),
		"[Desktop Entry]\nExec=/usr/bin/flatpak run --file-forwarding \"com.brave.Browser\" @@u %U @@\n")
	check(t, "exec", strings.Join(desktopExec("b.desktop"), "|"), "/usr/bin/flatpak|run|--file-forwarding|com.brave.Browser")
}

func TestIntegrate(t *testing.T) {
	home, _ := fakeHome(t)
	t.Setenv("APPIMAGE", home+`/Moje "gry" $x/wot.AppImage`)
	if err := integrate(); err != nil {
		t.Fatal(err)
	}
	b, _ := os.ReadFile(desktopPath())
	if want := `Exec="` + home + `/Moje \\"gry\\" \\$x/wot.AppImage" %f`; !strings.Contains(string(b), want) {
		t.Errorf("Exec:\n%s\nma być %s", b, want)
	}
	if err := unintegrate(); err != nil || integrated() {
		t.Error("unintegrate", err)
	}
}
