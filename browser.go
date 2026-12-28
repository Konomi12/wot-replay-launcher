package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
)

var chromiumRe = regexp.MustCompile(`(?i)chrom|brave|edge|vivaldi|thorium|helium`)

// openWindow otwiera adres w osobnym oknie bez paska adresu, jeśli jest
// przeglądarka z rodziny Chromium. W przeciwnym razie w zwykłej karcie.
func openWindow(url string) error {
	var tries [][]string
	if id, err := exec.Command("xdg-settings", "get", "default-web-browser").Output(); err == nil {
		if name := strings.TrimSpace(string(id)); chromiumRe.MatchString(name) {
			if argv := desktopExec(name); argv != nil {
				tries = append(tries, append(argv, "--app="+url))
			}
		}
	}
	for _, b := range []string{"chromium", "chromium-browser", "google-chrome-stable", "google-chrome", "brave", "brave-browser", "microsoft-edge-stable", "vivaldi-stable"} {
		tries = append(tries, []string{b, "--app=" + url})
	}
	tries = append(tries, []string{"xdg-open", url})
	var err error
	for _, argv := range tries {
		cmd := exec.Command(argv[0], argv[1:]...)
		cmd.Env = cleanEnv()
		if err = cmd.Start(); err == nil {
			go cmd.Wait()
			return nil
		}
	}
	return err
}

// desktopExec zwraca polecenie z pliku .desktop bez miejsc na adresy.
func desktopExec(id string) []string {
	dirs := []string{dataHome()}
	if d := os.Getenv("XDG_DATA_DIRS"); d != "" {
		dirs = append(dirs, strings.Split(d, ":")...)
	}
	dirs = append(dirs, "/usr/local/share", "/usr/share", "/var/lib/flatpak/exports/share",
		filepath.Join(dataHome(), "flatpak/exports/share"))
	for _, d := range dirs {
		b, err := os.ReadFile(filepath.Join(d, "applications", filepath.Base(id)))
		if err != nil {
			continue
		}
		for _, line := range strings.Split(string(b), "\n") {
			val, ok := strings.CutPrefix(line, "Exec=")
			if !ok {
				continue
			}
			var argv []string
			for _, f := range splitExec(val) {
				if !strings.HasPrefix(f, "%") && !strings.HasPrefix(f, "@@") {
					argv = append(argv, f)
				}
			}
			if len(argv) == 0 {
				return nil
			}
			return argv
		}
	}
	return nil
}

func splitExec(s string) (out []string) {
	for _, m := range regexp.MustCompile(`"([^"]*)"|(\S+)`).FindAllStringSubmatch(s, -1) {
		out = append(out, m[1]+m[2])
	}
	return
}
