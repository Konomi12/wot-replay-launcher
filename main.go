// WoT Replays + Aslain Compatibility Linux odtwarza powtórki World of Tanks i uruchamia
// Aslain's WoT Mod Manager na Linuksie przez Protona.
package main

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
)

const usage = `WoT Replays + Aslain Compatibility Linux

  (bez argumentów)       okno z powtórkami
  PLIK.wotreplay         odtwórz powtórkę
  --install              dodaj do menu i skojarz pliki .wotreplay
  --uninstall            cofnij --install
  --install-mod [PNG]    zainstaluj w grze mod z listą powtórek i osią czasu;
                         PNG to własna ikona zniszczenia na osi
  --uninstall-mod        usuń ten mod z gry
  --aslain [PLIK.exe]    otwórz przeglądarkę modów Aslaina; za pierwszym razem
                         pobierz jej instalator albo użyj podanego pliku
  --check                pokaż, co zostało wykryte
  --print PLIK           wypisz polecenie zamiast je uruchamiać
`

func main() {
	args := os.Args[1:]
	arg := ""
	if len(args) > 0 {
		arg = args[0]
	}
	die := func(err error) {
		if err != nil {
			fmt.Fprintln(os.Stderr, "błąd:", err)
			os.Exit(1)
		}
	}
	switch arg {
	case "-h", "--help":
		fmt.Print(usage)
	case "--install":
		die(integrate())
	case "--uninstall":
		die(unintegrate())
	case "--install-mod", "--uninstall-mod":
		s, _ := detect(loadConfig())
		if arg == "--install-mod" {
			die(s.installMod())
			if len(args) > 1 {
				die(s.setKillIcon(args[1]))
			}
			fmt.Println("Zainstalowano:", s.modPath())
		} else {
			die(s.uninstallMod())
			fmt.Println("Usunięto mod.")
		}
	case "--aslain":
		s, err := detect(loadConfig())
		die(err)
		die(checkAslain())
		switch {
		case len(args) > 1:
			p, err := filepath.Abs(args[1])
			die(err)
			die(checkSetup(p))
			die(s.runAslain(realPath(p)))
		case s.hasAslain():
			die(s.runAslain(s.aslainPath()))
		default:
			die(s.installAslain(func(string) {}))
		}
	case "--check":
		s, err := detect(loadConfig())
		fmt.Printf("Steam:    %s (flatpak: %v)\nGra:      %s\nWersja:   %s\nPrefix:   %s\nProton:   %s\nKontener: %s\nAslain:   %v\n",
			s.Steam, s.Flatpak, s.Game, s.Version, s.Prefix, s.Proton, s.Runtime, s.hasAslain())
		die(err)
		fmt.Printf("Powtórki: %d\n", len(newServer(&ui{}).replays(s.replays())))
	case "--print":
		if len(args) < 2 {
			die(errors.New("podaj plik"))
		}
		s, err := detect(loadConfig())
		die(err)
		p, err := filepath.Abs(args[1])
		die(err)
		_, err = readReplay(p)
		die(err)
		fmt.Println(describe(s.command(p)))
	case "":
		die(serve(newUI()))
	default:
		if strings.HasPrefix(arg, "--") {
			fmt.Fprint(os.Stderr, usage)
			os.Exit(2)
		}
		die(open(newUI(), arg))
	}
}

// open odtwarza jeden plik, np. po dwukliku w menedżerze plików.
func open(u *ui, path string) error {
	s, err := detect(loadConfig())
	if err != nil {
		return serve(u) // okno pokaże, czego brakuje, i pozwoli to ustawić
	}
	if path, err = filepath.Abs(path); err != nil {
		return err
	}
	r, err := checkReplay(path)
	if err != nil {
		u.fail("%s\n\n%v", filepath.Base(path), err)
		return err
	}
	if !samePatch(r.Version, s.Version) && !u.confirm("Odtwórz mimo to", "Anuluj", fmt.Sprintf(
		"Ta powtórka jest z wersji %s, a gra ma wersję %s.\n\nWoT zwykle nie odtwarza powtórek z innych wersji.", r.Version, s.Version)) {
		return nil
	}
	if err := runReplay(s, path); err != nil {
		u.fail("%v", err)
		return err
	}
	return nil
}
