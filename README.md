# WoT Replay Launcher

Okno ze wszystkimi powtórkami z World of Tanks na Linuksie: miniaturka czołgu,
data i mapa. Klikasz i gra się odpala, bez wpisywania poleceń Protona w terminalu.

![ikona](assets/icon.png)

## Użycie

1. Pobierz `WoT_Replay_Launcher-x86_64.AppImage` z [Releases](../../releases/latest).
2. Nadaj mu prawo do uruchamiania (Właściwości > Uprawnienia albo `chmod +x`).
3. Uruchom i kliknij powtórkę.

W **Ustawieniach** możesz dodać program do menu i skojarzyć z nim pliki
`.wotreplay`. Potem wystarczy dwuklik na powtórce.

## Czego potrzebuje

- World of Tanks ze Steama, uruchomiony przynajmniej raz (Steam tworzy wtedy prefix).
- Dowolnej przeglądarki. Z Chrome, Chromium, Brave, Edge lub Vivaldi program ma
  własne okno, z Firefoksem otwiera się w karcie.
- Komputera x86_64.
- Opcjonalnie `zenity` albo `kdialog` do przycisków „Wskaż…” i „Inny plik…”.

Miniaturki i nazwy czołgów są czytane z plików zainstalowanej gry. Program niczego
nie wysyła do internetu, a okno działa tylko na Twoim komputerze (`127.0.0.1`).

## Co wykrywa sam

- Steama: zwykłego, z Flatpaka i ze Snapa, oraz wszystkie jego biblioteki.
- Grę i jej region (`eu`, `na`, `asia`), także na innym dysku niż prefix.
- Protona, który ostatnio obsługiwał prefix (oficjalny albo GE).
- Steam Linux Runtime. Jeśli jest, gra działa w tym samym kontenerze co ze Steama.

Gdy czegoś nie znajdzie, powie czego. Wszystko można też podać w Ustawieniach.

## Gdy coś nie działa

- **„World of Tanks już działa”**: zamknij grę, bo nie da się włączyć dwóch naraz.
- **„Inna wersja”**: WoT zwykle nie odtwarza powtórek sprzed aktualizacji gry.
- **Gra się nie włącza**: wyłącz w Ustawieniach „Kontener Steama” i spróbuj ponownie.
  Log jest w `~/.cache/wot-replay-launcher/last.log`.
- `./WoT_Replay_Launcher-x86_64.AppImage --check` pokazuje, co zostało wykryte,
  a `--help` resztę opcji.

Sprawdzone na CachyOS ze zwykłym Steamem, GE-Protonem i grą na innym dysku niż
prefix. Steam z Flatpaka i Snapa jest obsługiwany, ale nie był testowany w praktyce.

## Budowanie

```sh
./build.sh
```

Projekt nieoficjalny, niezwiązany z Wargaming ani Valve.
