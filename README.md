# WoT Replays + Aslain Compatibility Linux

Okno ze wszystkimi powtórkami z World of Tanks na Linuksie: miniaturka czołgu,
data i mapa. Klikasz i gra się odpala, bez wpisywania poleceń Protona w terminalu.
Do tego mody Aslaina: program sam pobiera ich instalator i uruchamia go tam, gdzie masz grę.

![ikona](assets/icon.png)

## Użycie

1. Pobierz `WoT_Replays_Aslain_Compatibility_Linux-x86_64.AppImage` z [Releases](../../releases/latest).
2. Nadaj mu prawo do uruchamiania (Właściwości > Uprawnienia albo `chmod +x`).
3. Uruchom i kliknij powtórkę.

W **Ustawieniach** możesz dodać program do menu i skojarzyć z nim pliki
`.wotreplay`. Potem wystarczy dwuklik na powtórce.

## Mody Aslaina

Przycisk **Mody Aslaina** pobiera [Aslain's WoT Mod Manager](https://wgmods.net/46/)
z oficjalnej strony wgmods.net i uruchamia go w prefixie gry, więc Aslain sam znajduje
World of Tanks.

1. Zamknij grę, kliknij **Pobierz i zainstaluj** i zaakceptuj umowę Aslaina.
2. Otworzy się przeglądarka modów. Zaznacz mody i kliknij **Zainstaluj**.
3. Zamknij Aslaina i włącz grę ze Steama.

Następnym razem ten sam przycisk od razu otwiera przeglądarkę modów. Jeśli masz już
instalator na dysku, użyj **Wskaż plik .exe…**.

Aslain ma domyślnie włączoną „czystą instalację”, która usuwa wszystkie inne mody z gry.
Mod z powtórkami program przywróci po zamknięciu Aslaina. Inne własne mody dodaj
w Aslainie w Ustawienia > Własne mody albo wyłącz tę opcję.

Aslain's WoT Mod Manager nie jest częścią tego projektu i ma własną licencję.

## Mod do gry

Przycisk **Mod do gry** instaluje w World of Tanks mod, z którym powtórki
odtwarzasz bez wychodzenia z gry. Zamknij grę, kliknij **Zainstaluj** i włącz ją ponownie.

- **Lista powtórek** z czołgiem, mapą i datą: przycisk „Powtórki” na ekranie
  logowania i w garażu albo klawisz **F9**.
- **Oś czasu** w trakcie powtórki. Klikasz albo przeciągasz, żeby przewinąć.
  Zielone słupki to zadane obrażenia, czerwone otrzymane (wyższy = więcej),
  a ikonki pod osią to Twoje zniszczenia.
- **Tempo** od 1/16 do 16x, pauza, skoki o 10 i 30 sekund oraz do poprzedniego
  i następnego trafienia.
- **Kamera** z nagrania, wokół czołgu albo wolny lot (WSAD, Q i E w górę i w dół,
  I i K szybciej i wolniej, obrót z prawym przyciskiem myszy).
- **F9** chowa i pokazuje oś czasu.

![oś czasu](docs/os-czasu.png)

Przy pierwszym odtworzeniu mod sam przewija powtórkę na koniec i z powrotem, żeby
znaleźć trafienia. Trwa to kilka sekund, a wynik jest zapamiętany. Trafień w czołgi,
których nie było widać, gra nie zapisuje w powtórce, więc nie ma ich też na osi.

Z garażu gra uruchomi się najpierw ponownie (około pół minuty), bo po połączeniu
z serwerem powtórka wywala ją do pulpitu. Potem kolejne powtórki włączają się od razu,
a do garażu wrócisz przyciskiem „Wejdź!" na ekranie logowania.

Po aktualizacji World of Tanks kliknij w tym samym miejscu **Zaktualizuj**. **Usuń mod**
kasuje tylko jego pliki, innych modów nie rusza. Klawisz, przyciski i położenie osi
zmienisz w `mods/configs/replay_browser.json` w folderze gry. Ikonę zniszczenia możesz
podmienić na własny plik PNG przyciskiem w oknie moda.

Mod nie zmienia niczego w zwykłych bitwach. Sam plik `.wotmod` jest też w Releases:
na Windowsie wrzuć go do `mods/<wersja gry>/`.

## Czego potrzebuje

- World of Tanks ze Steama, uruchomiony przynajmniej raz (Steam tworzy wtedy prefix).
- Dowolnej przeglądarki. Z Chrome, Chromium, Brave, Edge lub Vivaldi program ma
  własne okno, z Firefoksem otwiera się w karcie.
- Komputera x86_64.
- Opcjonalnie `zenity` albo `kdialog` do przycisków „Wskaż…” i „Inny plik…”.

Miniaturki i nazwy czołgów są czytane z plików zainstalowanej gry. Program łączy
się z internetem tylko po kliknięciu pobierania Aslaina, a okno działa tylko na Twoim
komputerze (`127.0.0.1`).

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
- `./WoT_Replays_Aslain_Compatibility_Linux-x86_64.AppImage --check` pokazuje, co zostało wykryte,
  a `--help` resztę opcji.

Sprawdzone na CachyOS ze zwykłym Steamem, GE-Protonem i grą na innym dysku niż
prefix. Steam z Flatpaka i Snapa jest obsługiwany, ale nie był testowany w praktyce.

Mod był testowany z grą 2.4.2.2 na Linuksie, na kopii gry bez połączenia z serwerem:
ekran logowania, ponowne uruchomienie i powtórki. Windows nie był jeszcze sprawdzony.

## Budowanie

```sh
./build.sh
```

Źródła moda są w `mod/`. Gotowy plik `assets/replay_browser.wotmod` tworzy
`mod/build.py python2.7`, bo gra używa Pythona 2.7. Napisy w modzie używają czcionki
Open Sans Condensed na licencji OFL.

Projekt nieoficjalny, niezwiązany z Wargaming, Valve ani Aslainem.
