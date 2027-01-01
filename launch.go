package main

import (
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"
)

// cleanEnv zwraca środowisko bez zmiennych dodanych przez AppImage.
func cleanEnv() []string {
	var out []string
	for _, e := range os.Environ() {
		k, _, _ := strings.Cut(e, "=")
		switch k {
		case "APPIMAGE", "APPDIR", "ARGV0", "OWD":
			continue
		}
		out = append(out, e)
	}
	return out
}

// winPath: w prefixach Protona dysk Z: to zawsze katalog główny Linuksa.
func winPath(p string) string { return "Z:" + strings.ReplaceAll(p, "/", `\`) }

// command buduje polecenie, które odtwarza powtórkę.
func (s *setup) command(replayPath string) *exec.Cmd {
	replayPath = realPath(replayPath)
	return s.proton(filepath.Dir(replayPath), s.exe(), winPath(replayPath))
}

// proton buduje polecenie: [kontener] proton run <program> <argumenty>. Folder
// dir ma być widoczny dla programu także w kontenerze; "" = wystarczą gra i prefix.
func (s *setup) proton(dir string, args ...string) *exec.Cmd {
	tools, mounts := s.Proton, s.Game
	if dir != "" {
		mounts += ":" + dir
	}
	argv := append([]string{filepath.Join(s.Proton, "proton"), "run"}, args...)
	if s.Runtime != "" {
		argv = append([]string{filepath.Join(s.Runtime, "_v2-entry-point"), "--verb=run", "--"}, argv...)
		tools += ":" + s.Runtime
		mounts += ":" + s.Runtime
	}
	// Te same zmienne ustawia Steam. Bez INSTALL_PATH i LIBRARY_PATHS Proton
	// skasowałby z prefixu dysk S:, którego używa Game Center.
	env := []string{
		"STEAM_COMPAT_DATA_PATH=" + s.Prefix,
		"STEAM_COMPAT_CLIENT_INSTALL_PATH=" + s.Steam,
		"STEAM_COMPAT_INSTALL_PATH=" + s.Install,
		"STEAM_COMPAT_LIBRARY_PATHS=" + strings.Join(s.Libraries, ":"),
		"STEAM_COMPAT_TOOL_PATHS=" + tools,
		"STEAM_COMPAT_MOUNTS=" + mounts,
		"STEAM_COMPAT_APP_ID=" + wotAppID,
	}
	if s.Flatpak {
		args := []string{"run", "--command=" + argv[0], "--cwd=" + s.Game}
		if dir != "" {
			args = append(args, "--filesystem="+dir+":ro")
		}
		for _, e := range env {
			args = append(args, "--env="+e)
		}
		cmd := exec.Command("flatpak", append(append(args, flatpakSteam), argv[1:]...)...)
		cmd.Env = cleanEnv()
		return cmd
	}
	cmd := exec.Command(argv[0], argv[1:]...)
	cmd.Dir = s.Game
	cmd.Env = append(cleanEnv(), env...)
	return cmd
}

// running sprawdza, czy działa proces, którego polecenie zawiera daną nazwę.
var running = func(name string) bool {
	files, _ := filepath.Glob("/proc/[0-9]*/cmdline")
	for _, f := range files {
		if b, err := os.ReadFile(f); err == nil && strings.Contains(string(b), name) {
			return true
		}
	}
	return false
}

func logPath() string { return filepath.Join(cacheDir(), "last.log") }

var errRunning = errors.New("World of Tanks już działa. Zamknij grę i spróbuj ponownie.")

// checkReplay sprawdza, czy da się teraz odtworzyć ten plik.
func checkReplay(path string) (*replay, error) {
	if !filepath.IsAbs(path) {
		return nil, errors.New("nieprawidłowa ścieżka powtórki")
	}
	if running("WorldOfTanks.exe") {
		return nil, errRunning
	}
	return readReplay(path)
}

// runReplay uruchamia grę i czeka na jej zamknięcie.
func runReplay(s *setup, path string) error {
	took, err := logged(s.command(path))
	// Gra potrafi zwrócić niezerowy kod przy zwykłym wyjściu, więc za błąd
	// uznajemy tylko szybkie padnięcie.
	if err != nil && took < 20*time.Second {
		return failed("World of Tanks", err)
	}
	return nil
}

func tail(path string, n int) string {
	b, _ := os.ReadFile(path)
	lines := strings.Split(strings.TrimSpace(string(b)), "\n")
	if len(lines) > n {
		lines = lines[len(lines)-n:]
	}
	return strings.Join(lines, "\n")
}

// describe wypisuje polecenie w formie, którą można wkleić do terminala.
func describe(cmd *exec.Cmd) string {
	q := func(s string) string { return "'" + strings.ReplaceAll(s, "'", `'\''`) + "'" }
	var b strings.Builder
	if cmd.Dir != "" {
		b.WriteString("cd " + q(cmd.Dir) + " && \\\n")
	}
	for _, e := range cmd.Env {
		if k, v, _ := strings.Cut(e, "="); strings.HasPrefix(k, "STEAM_COMPAT_") {
			b.WriteString(k + "=" + q(v) + " \\\n")
		}
	}
	for i, a := range cmd.Args {
		if i > 0 {
			b.WriteByte(' ')
		}
		b.WriteString(q(a))
	}
	return b.String()
}
