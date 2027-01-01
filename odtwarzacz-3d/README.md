# Odtwarzacz powtórek WoT w 3D (bez gry)

> **Wersja robocza, jeszcze niegotowa.** Repo zawiera sam kod. Mapy, modele i tekstury
> trzeba raz wyciągnąć z własnej instalacji gry (niżej).

Otwórz `WoT-Odtwarzacz/WoT-Odtwarzacz.html` w przeglądarce i przeciągnij na stronę
plik `.wotreplay`. Folder `dane` musi leżeć obok tego pliku.

- 1 / 2 / 3: za czołgiem, celownik, wolna kamera
- mysz: obrót, kółko: odległość lub zoom
- WASD, Q/E, Shift: latanie
- F: następny czołg, klik na liście: wybrany czołg
- spacja: pauza, strzałki: 5 s w tył i w przód

Gdy brakuje mapy w `dane/mapy`, bitwa odtwarza się na płaskiej minimapie.

## Budowanie i aktualizacje gry

Na komputerze z grą (Python 3.9+, Pillow, numpy):

```sh
python3 src/build.py
```

Eksport się wznawia. Po aktualizacji gry dodaj `--od-nowa`.

Projekt nieoficjalny. Modele, mapy i tekstury są własnością Wargaming.
