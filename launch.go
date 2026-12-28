package main

import (
	"errors"
	"fmt"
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

// command buduje polecenie: [kontener] proton run WorldOfTanks.exe <powtórka>.
func (s *setup) command(replayPath string) *exec.Cmd {
	replayPath = realPath(replayPath)
	replayDir := filepath.Dir(replayPath)
	tools, mounts := s.Proton, s.Game+":"+replayDir
	argv := []string{filepath.Join(s.Proton, "proton"), "run", s.exe(), winPath(replayPath)}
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
		args := []string{"run", "--command=" + argv[0], "--cwd=" + s.Game, "--filesystem=" + replayDir + ":ro"}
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
func running(name string) bool {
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
	os.MkdirAll(cacheDir(), 0o755)
	logf, err := os.Create(logPath())
	if err != nil {
		return err
	}
	defer logf.Close()
	cmd := s.command(path)
	fmt.Fprintf(logf, "%s\n\n", describe(cmd))
	cmd.Stdout, cmd.Stderr = logf, logf
	start := time.Now()
	err = cmd.Run()
	took := time.Since(start)
	fmt.Fprintf(logf, "\nkoniec po %s: %v\n", took.Round(time.Second), err)
	// Gra potrafi zwrócić niezerowy kod przy zwykłym wyjściu, więc za błąd
	// uznajemy tylko szybkie padnięcie.
	if err != nil && took < 20*time.Second {
		return fmt.Errorf("Gra nie wystartowała (%v).\n\n%s\n\nCały log: %s", err, tail(logPath(), 8), logPath())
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
