package main

import (
	_ "embed"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
)

//go:embed assets/icon.png
var iconPNG []byte

//go:embed assets/wot-replay-launcher.desktop
var desktopTemplate string

const mimeXML = `<?xml version="1.0" encoding="UTF-8"?>
<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">
  <mime-type type="application/x-wotreplay">
    <comment>World of Tanks replay</comment>
    <comment xml:lang="pl">Powtórka World of Tanks</comment>
    <glob pattern="*.wotreplay"/>
  </mime-type>
</mime-info>
`

func desktopPath() string { return filepath.Join(dataHome(), "applications", appID+".desktop") }
func mimePath() string    { return filepath.Join(dataHome(), "mime/packages", appID+".xml") }
func iconPath() string {
	return filepath.Join(dataHome(), "icons/hicolor/256x256/apps", appID+".png")
}

func integrated() bool { return isFile(desktopPath()) }

// integrate dodaje wpis w menu i otwieranie .wotreplay dwuklikiem, tylko dla
// bieżącego użytkownika.
func integrate() error {
	self := os.Getenv("APPIMAGE")
	if self == "" {
		var err error
		if self, err = os.Executable(); err != nil {
			return err
		}
	}
	if strings.ContainsAny(self, "\n") {
		return errors.New("nieobsługiwana ścieżka programu")
	}
	// Cytowanie wg Desktop Entry Specification; w pliku ukośniki są podwajane.
	exe := strings.NewReplacer(`\`, `\\\\`, `"`, `\\"`, "`", "\\\\`", `$`, `\\$`, `%`, `%%`).Replace(self)
	desktop := strings.Replace(desktopTemplate, "Exec="+appID+" %f", `Exec="`+exe+`" %f`, 1)
	for path, data := range map[string][]byte{
		desktopPath(): []byte(desktop),
		mimePath():    []byte(mimeXML),
		iconPath():    iconPNG,
	} {
		if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
			return err
		}
		if err := os.WriteFile(path, data, 0o644); err != nil {
			return err
		}
	}
	refreshDesktop()
	quiet("xdg-mime", "default", appID+".desktop", "application/x-wotreplay")
	return nil
}

func unintegrate() error {
	for _, p := range []string{desktopPath(), mimePath(), iconPath()} {
		if err := os.Remove(p); err != nil && !os.IsNotExist(err) {
			return err
		}
	}
	refreshDesktop()
	return nil
}

func refreshDesktop() {
	quiet("update-mime-database", filepath.Join(dataHome(), "mime"))
	quiet("update-desktop-database", filepath.Join(dataHome(), "applications"))
}

// quiet: te narzędzia są opcjonalne, brak któregoś nie jest błędem.
func quiet(name string, args ...string) {
	cmd := exec.Command(name, args...)
	cmd.Env = cleanEnv()
	cmd.Run()
}
