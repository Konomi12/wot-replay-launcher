package main

import (
	"encoding/binary"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"time"
)

const replayMagic = 0x11343212

type replay struct {
	Path    string
	When    time.Time
	Vehicle string // identyfikator z gry, np. "ussr-R45_IS-7"
	Map     string
	MapID   string // np. "10_hills"
	Player  string
	Version string // np. "2.4.2.2"
}

var versionRe = regexp.MustCompile(`\d+(?:\.\d+)+`)

// readReplay czyta tylko nagłówek JSON z początku pliku.
func readReplay(path string) (*replay, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	st, err := f.Stat()
	if err != nil {
		return nil, err
	}
	var h struct{ Magic, Blocks, Size uint32 }
	if err := binary.Read(f, binary.LittleEndian, &h); err != nil || h.Magic != replayMagic {
		return nil, errors.New("to nie jest plik powtórki World of Tanks (albo jest uszkodzony)")
	}
	if h.Blocks == 0 || int64(h.Size) > st.Size() {
		return nil, errors.New("powtórka jest niekompletna")
	}
	buf := make([]byte, h.Size)
	if _, err := io.ReadFull(f, buf); err != nil {
		return nil, errors.New("powtórka jest niekompletna")
	}
	var d struct {
		DateTime             string `json:"dateTime"`
		MapDisplayName       string `json:"mapDisplayName"`
		MapName              string `json:"mapName"`
		PlayerVehicle        string `json:"playerVehicle"`
		PlayerName           string `json:"playerName"`
		ClientVersionFromXML string `json:"clientVersionFromXml"`
	}
	if err := json.Unmarshal(buf, &d); err != nil {
		return nil, errors.New("nie da się odczytać nagłówka powtórki")
	}
	r := &replay{
		Path:    path,
		When:    st.ModTime(),
		Vehicle: d.PlayerVehicle,
		Map:     d.MapDisplayName,
		MapID:   d.MapName,
		Player:  d.PlayerName,
		Version: versionRe.FindString(d.ClientVersionFromXML),
	}
	if r.Map == "" {
		r.Map = d.MapName
	}
	if t, err := time.ParseInLocation("02.01.2006 15:04:05", d.DateTime, time.Local); err == nil {
		r.When = t
	}
	return r, nil
}

// tankName: "germany-G04_PzVI_Tiger_I" -> "PzVI Tiger I".
func tankName(s string) string {
	if _, rest, ok := strings.Cut(s, "-"); ok {
		s = rest
	}
	if id, rest, ok := strings.Cut(s, "_"); ok && regexp.MustCompile(`^[A-Za-z]+\d+$`).MatchString(id) {
		s = rest
	}
	return strings.ReplaceAll(s, "_", " ")
}

// listReplays zwraca czytelne powtórki, od najnowszej. Pliki, których nie da
// się odczytać (np. temp.wotreplay w trakcie bitwy), są pomijane: read zwraca nil.
func listReplays(dir string, read func(string, os.FileInfo) *replay) []*replay {
	ents, _ := os.ReadDir(dir)
	var out []*replay
	for _, e := range ents {
		if e.IsDir() || !isReplayName(e.Name()) {
			continue
		}
		st, err := e.Info()
		if err != nil {
			continue
		}
		if r := read(filepath.Join(dir, e.Name()), st); r != nil {
			out = append(out, r)
		}
	}
	sort.SliceStable(out, func(i, j int) bool { return out[i].When.After(out[j].When) })
	return out
}

func isReplayName(s string) bool { return strings.EqualFold(filepath.Ext(s), ".wotreplay") }

// samePatch porównuje trzy pierwsze człony wersji (2.4.2.0 i 2.4.2.2 to ta sama łatka).
func samePatch(a, b string) bool {
	if a == "" || b == "" {
		return true // nie wiemy, więc nie straszymy
	}
	cut := func(s string) string {
		p := strings.Split(s, ".")
		if len(p) > 3 {
			p = p[:3]
		}
		return strings.Join(p, ".")
	}
	return cut(a) == cut(b)
}
