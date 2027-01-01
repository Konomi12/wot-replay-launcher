package main

import (
	"errors"
	"fmt"
	"html"
	"os"
	"os/exec"
	"strings"
)

// ui pokazuje systemowe okienka przez zenity albo kdialog. Bez nich program
// też działa, tylko nie ma przycisków wyboru pliku i folderu.
type ui struct{ kind string }

const appTitle = "WoT Replays + Aslain Compatibility Linux"

func newUI() *ui {
	if os.Getenv("DISPLAY") == "" && os.Getenv("WAYLAND_DISPLAY") == "" {
		return &ui{}
	}
	order := []string{"zenity", "kdialog"}
	if strings.Contains(os.Getenv("XDG_CURRENT_DESKTOP"), "KDE") {
		order = []string{"kdialog", "zenity"}
	}
	for _, k := range order {
		if _, err := exec.LookPath(k); err == nil {
			return &ui{k}
		}
	}
	return &ui{}
}

// run zwraca wyjście programu; ok=false oznacza "Anuluj" lub zamknięcie okna.
func (u *ui) run(args ...string) (string, bool) {
	cmd := exec.Command(u.kind, args...)
	cmd.Env = cleanEnv()
	out, err := cmd.Output()
	var ee *exec.ExitError
	if errors.As(err, &ee) && ee.ExitCode() != 1 {
		fmt.Fprintf(os.Stderr, "%s: %v\n%s", u.kind, err, ee.Stderr)
	}
	return strings.TrimRight(string(out), "\n"), err == nil
}

func (u *ui) fail(format string, a ...any) {
	text := fmt.Sprintf(format, a...)
	fmt.Fprintln(os.Stderr, text)
	switch u.kind {
	case "zenity":
		u.run("--error", "--no-markup", "--width=460", "--title="+appTitle, "--text="+text)
	case "kdialog":
		u.run("--title", appTitle, "--error", kdText(text))
	default:
		quiet("notify-send", "-a", appTitle, appTitle, text)
	}
}

func (u *ui) confirm(yes, no, text string) bool {
	switch u.kind {
	case "zenity":
		_, ok := u.run("--question", "--no-markup", "--width=460", "--title="+appTitle,
			"--ok-label="+yes, "--cancel-label="+no, "--text="+text)
		return ok
	case "kdialog":
		_, ok := u.run("--title", appTitle, "--yes-label", yes, "--no-label", no, "--yesno", kdText(text))
		return ok
	}
	return true // nie ma jak zapytać
}

func (u *ui) openFile(dir string) (string, bool) {
	switch u.kind {
	case "zenity":
		return u.run("--file-selection", "--title=Wybierz powtórkę", "--filename="+dir+"/",
			"--file-filter=Powtórki WoT | *.wotreplay", "--file-filter=Wszystkie pliki | *")
	case "kdialog":
		return u.run("--title", "Wybierz powtórkę", "--getopenfilename", dir, "*.wotreplay|Powtórki WoT")
	}
	return "", false
}

func (u *ui) openImage(dir string) (string, bool) {
	switch u.kind {
	case "zenity":
		return u.run("--file-selection", "--title=Wybierz ikonę", "--filename="+dir+"/", "--file-filter=Obrazki PNG | *.png *.PNG")
	case "kdialog":
		return u.run("--title", "Wybierz ikonę", "--getopenfilename", dir, "*.png *.PNG|Obrazki PNG")
	}
	return "", false
}

func (u *ui) openSetup(dir string) (string, bool) {
	switch u.kind {
	case "zenity":
		return u.run("--file-selection", "--title=Wybierz instalator Aslaina", "--filename="+dir+"/", "--file-filter=Programy Windows | *.exe *.EXE")
	case "kdialog":
		return u.run("--title", "Wybierz instalator Aslaina", "--getopenfilename", dir, "*.exe *.EXE|Programy Windows")
	}
	return "", false
}

func (u *ui) openDir(title, dir string) (string, bool) {
	switch u.kind {
	case "zenity":
		return u.run("--file-selection", "--directory", "--title="+title, "--filename="+dir+"/")
	case "kdialog":
		return u.run("--title", title, "--getexistingdirectory", dir)
	}
	return "", false
}

func kdText(s string) string { return strings.ReplaceAll(html.EscapeString(s), "\n", "<br>") }
