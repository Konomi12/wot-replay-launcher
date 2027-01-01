package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"
)

// Aslain's WoT Mod Manager to program dla Windows. Działa w prefixie gry, więc
// sam znajduje w nim World of Tanks. Nie dołączamy go: instalator pochodzi
// z wgmods.net (oficjalna strona z modami Wargamingu) albo od użytkownika.
const (
	aslainAPI  = "https://wgmods.net/api/mods/46/"
	aslainExe  = "Aslain.WoTModManager"
	aslainHome = `Program Files/Aslain's WoT Mod Manager/` + aslainExe + ".exe"
	maxSetup   = 200 << 20
)

var errAslain = errors.New("Aslain jest jeszcze otwarty. Zamknij go i spróbuj ponownie.")

func (s *setup) aslainPath() string { return filepath.Join(s.Prefix, "pfx/drive_c", aslainHome) }
func (s *setup) hasAslain() bool    { return s.Prefix != "" && isFile(s.aslainPath()) }

// checkAslain: mody można zmieniać tylko przy zamkniętej grze.
func checkAslain() error {
	if running("WorldOfTanks.exe") {
		return errors.New("Zamknij World of Tanks i spróbuj ponownie. Przy włączonej grze nie da się zmieniać modów.")
	}
	if running(aslainExe) {
		return errAslain
	}
	return nil
}

// runAslain uruchamia instalator albo sam program i czeka, aż zostanie zamknięty.
func (s *setup) runAslain(exe string) error {
	installer := exe != s.aslainPath()
	restore := s.keepMod()
	cmd := s.proton(filepath.Dir(exe), winPath(exe))
	if !installer {
		cmd = s.proton("", `C:\`+strings.ReplaceAll(aslainHome, "/", `\`))
	}
	done, opened := make(chan struct{}), make(chan bool)
	go func() { opened <- watchAslain(done) }()
	took, err := logged(cmd)
	close(done)
	if seen := <-opened; installer && err == nil && !seen && s.hasAslain() {
		return s.runAslain(s.aslainPath()) // instalator nie otworzył programu sam
	}
	if rerr := restore(); rerr != nil {
		return fmt.Errorf("Aslain usunął mod z powtórkami, a ja nie mogę go przywrócić: %w.\n\nPóźniej kliknij Mod do gry > Zainstaluj.", rerr)
	}
	// Anulowany instalator też kończy się błędem, ale dopiero po kliknięciu.
	limit := 20 * time.Second
	if installer {
		limit = 4 * time.Second
	}
	if err != nil && took < limit {
		return failed("Aslain", err)
	}
	return nil
}

// watchAslain wraca, gdy program jest zamknięty, i mówi, czy w ogóle był otwarty.
// Instalator potrafi otworzyć go na końcu, a program przy aktualizacji uruchamia
// się od nowa, więc samo wyjście z Protona (done) to za mało.
func watchAslain(done <-chan struct{}) (seen bool) {
	for idle := 0; idle < 2; {
		select {
		case <-done:
			idle++
		default:
		}
		if running(aslainExe + ".exe") {
			seen, idle = true, 0
		}
		time.Sleep(time.Second)
	}
	return seen
}

// keepMod zapamiętuje mod z powtórkami. Zwrócona funkcja przywraca go, jeśli
// "czysta instalacja" Aslaina (domyślnie włączona) skasowała go z innymi modami.
func (s *setup) keepMod() func() error {
	had := len(modFiles(s.Game)) > 0
	icon, _ := os.ReadFile(s.killIconPath())
	return func() error {
		if !had || len(modFiles(s.Game)) > 0 {
			return nil
		}
		if err := s.installMod(); err != nil {
			return err
		}
		if icon != nil && !isFile(s.killIconPath()) {
			return writeAtomic(s.killIconPath(), icon)
		}
		return nil
	}
}

// checkSetup odrzuca pliki, które nie są programem dla Windows.
func checkSetup(path string) error {
	f, err := os.Open(path)
	if err != nil {
		return err
	}
	defer f.Close()
	b := make([]byte, 2)
	if _, err := io.ReadFull(f, b); err != nil || string(b) != "MZ" {
		return errors.New("to nie jest instalator dla Windows (.exe)")
	}
	return nil
}

var web = &http.Client{
	Timeout: 10 * time.Minute,
	CheckRedirect: func(r *http.Request, via []*http.Request) error {
		if len(via) > 5 || !official(r.URL) {
			return errors.New("nieoczekiwane przekierowanie")
		}
		return nil
	},
}

// official: instalator pobieramy tylko z serwerów Wargamingu.
func official(u *url.URL) bool {
	h := u.Hostname()
	return u.Scheme == "https" && u.User == nil && (h == "wgmods.net" || h == "wgcdn.co" || strings.HasSuffix(h, ".wgcdn.co"))
}

func fetch(u string, limit int64) ([]byte, error) {
	req, err := http.NewRequest("GET", u, nil)
	if err != nil {
		return nil, err
	}
	if !official(req.URL) {
		return nil, fmt.Errorf("nieoczekiwany adres: %s", u)
	}
	req.Header.Set("X-Requested-With", "XMLHttpRequest") // bez tego API zwraca 404
	resp, err := web.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("serwer odpowiedział: %s", resp.Status)
	}
	b, err := io.ReadAll(io.LimitReader(resp.Body, limit+1))
	if err == nil && int64(len(b)) > limit {
		err = errors.New("plik jest za duży")
	}
	return b, err
}

// setupInfo wyjmuje z odpowiedzi wgmods.net adres i rozmiar najnowszego instalatora.
func setupInfo(b []byte) (string, int64, error) {
	var mod struct {
		Versions []struct {
			Visible bool   `json:"is_visible"`
			Created string `json:"created_at"`
			URL     string `json:"download_url"`
			Size    int64  `json:"version_file_size"`
		}
	}
	if err := json.Unmarshal(b, &mod); err != nil {
		return "", 0, err
	}
	best := -1
	for i, v := range mod.Versions {
		if v.Visible && strings.HasSuffix(strings.ToLower(v.URL), ".exe") && (best < 0 || v.Created > mod.Versions[best].Created) {
			best = i
		}
	}
	if best < 0 {
		return "", 0, errors.New("nie ma tam instalatora")
	}
	return mod.Versions[best].URL, mod.Versions[best].Size, nil
}

// downloadAslain pobiera najnowszy instalator i zwraca ścieżkę do niego.
func downloadAslain() (string, error) {
	fail := func(err error) (string, error) {
		return "", fmt.Errorf("Nie udało się pobrać Aslaina: %w.\n\nMożesz pobrać go ręcznie z https://wgmods.net/46/ i kliknąć „Wskaż plik .exe…”.", err)
	}
	b, err := fetch(aslainAPI, 4<<20)
	if err != nil {
		return fail(err)
	}
	u, size, err := setupInfo(b)
	if err != nil {
		return fail(err)
	}
	if b, err = fetch(u, maxSetup); err != nil {
		return fail(err)
	}
	if size > 0 && int64(len(b)) != size || !bytes.HasPrefix(b, []byte("MZ")) {
		return fail(errors.New("plik jest uszkodzony"))
	}
	path := filepath.Join(cacheDir(), "Aslain_WoT_Mod_Manager_Setup.exe")
	return path, writeAtomic(path, b)
}

// installAslain pobiera instalator, pokazuje go i sprząta po nim.
func (s *setup) installAslain(stage func(string)) error {
	stage("download")
	path, err := downloadAslain()
	if err != nil {
		return err
	}
	defer os.Remove(path)
	stage("aslain")
	return s.runAslain(path)
}

// logged uruchamia polecenie, zapisuje jego wyjście do logu i mierzy czas.
func logged(cmd *exec.Cmd) (time.Duration, error) {
	os.MkdirAll(cacheDir(), 0o755)
	logf, err := os.Create(logPath())
	if err != nil {
		return 0, err
	}
	defer logf.Close()
	fmt.Fprintf(logf, "%s\n\n", describe(cmd))
	cmd.Stdout, cmd.Stderr = logf, logf
	start := time.Now()
	err = cmd.Run()
	took := time.Since(start)
	fmt.Fprintf(logf, "\nkoniec po %s: %v\n", took.Round(time.Second), err)
	return took, err
}

func failed(what string, err error) error {
	return fmt.Errorf("%s: nie udało się uruchomić (%v).\n\n%s\n\nCały log: %s", what, err, tail(logPath(), 8), logPath())
}
