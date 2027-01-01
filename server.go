package main

import (
	"crypto/rand"
	_ "embed"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

//go:embed assets/index.html
var indexHTML []byte

// server obsługuje okno programu. Słucha tylko na 127.0.0.1, a każdy adres
// zawiera losowy token, więc inne strony i programy nie mają do niego dostępu.
type server struct {
	ui     *ui
	mu     sync.Mutex
	assets *gameAssets
	key    string // gra+wersja, dla której zbudowano assets
	cache  map[string]cached
	busy   string // co uruchomiliśmy: "replay", "download", "aslain" albo nic
	subs   map[chan string]bool
	change chan struct{}
}

type cached struct {
	mod  time.Time
	size int64
	r    *replay
}

func newServer(u *ui) *server {
	return &server{ui: u, cache: map[string]cached{}, subs: map[chan string]bool{}, change: make(chan struct{}, 1)}
}

// serve otwiera okno i działa, dopóki jest otwarte albo trwa gra.
func serve(u *ui) error {
	l, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		return err
	}
	raw := make([]byte, 16)
	if _, err := rand.Read(raw); err != nil {
		return err
	}
	token := hex.EncodeToString(raw)
	s := newServer(u)
	go http.Serve(l, s.handler(token, l.Addr().String()))

	url := fmt.Sprintf("http://%s/%s/", l.Addr(), token)
	fmt.Println(url)
	if os.Getenv("WOT_REPLAY_NO_BROWSER") == "" {
		if err := openWindow(url); err != nil {
			u.fail("Nie mogę otworzyć przeglądarki (%v).\n\nOtwórz ręcznie:\n%s", err, url)
		}
	}
	s.waitUntilUnused(2*time.Minute, 5*time.Second)
	return nil
}

// waitUntilUnused: start to czas na otwarcie okna, grace na odświeżenie strony.
func (s *server) waitUntilUnused(start, grace time.Duration) {
	wait := start
	for {
		s.mu.Lock()
		used := len(s.subs) > 0 || s.busy != ""
		s.mu.Unlock()
		if used {
			<-s.change
			wait = grace
			continue
		}
		select {
		case <-s.change:
		case <-time.After(wait):
			return
		}
	}
}

func (s *server) changed() {
	select {
	case s.change <- struct{}{}:
	default:
	}
}

func (s *server) handler(token, host string) http.Handler {
	m := http.NewServeMux()
	m.HandleFunc("GET /{$}", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Write(indexHTML)
	})
	m.HandleFunc("GET /icon.png", func(w http.ResponseWriter, r *http.Request) { sendImage(w, iconPNG) })
	m.HandleFunc("GET /tank/{id}", func(w http.ResponseWriter, r *http.Request) {
		sendImage(w, s.gameAssets().tankImage(r.PathValue("id")))
	})
	m.HandleFunc("GET /map/{id}", func(w http.ResponseWriter, r *http.Request) { sendImage(w, s.gameAssets().mapImage(r.PathValue("id"))) })
	m.HandleFunc("GET /state", func(w http.ResponseWriter, r *http.Request) { reply(w, s.state(), nil) })
	m.HandleFunc("GET /events", s.events)
	m.HandleFunc("POST /play", s.play)
	m.HandleFunc("POST /settings", s.saveSettings)
	m.HandleFunc("POST /browse/{what}", s.browse)
	m.HandleFunc("POST /integrate", func(w http.ResponseWriter, r *http.Request) {
		if integrated() {
			reply(w, nil, unintegrate())
		} else {
			reply(w, nil, integrate())
		}
	})
	m.HandleFunc("POST /mod/{action}", s.mod)
	m.HandleFunc("POST /aslain/{action}", s.aslain)
	inner := http.StripPrefix("/"+token, m)
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Host != host || !strings.HasPrefix(r.URL.Path, "/"+token+"/") {
			http.NotFound(w, r)
			return
		}
		h := w.Header()
		h.Set("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'")
		h.Set("Referrer-Policy", "no-referrer")
		h.Set("X-Content-Type-Options", "nosniff")
		inner.ServeHTTP(w, r)
	})
}

func sendImage(w http.ResponseWriter, b []byte) {
	if b == nil {
		w.WriteHeader(http.StatusNotFound)
		return
	}
	w.Header().Set("Content-Type", "image/png")
	w.Header().Set("Cache-Control", "max-age=86400")
	w.Write(b)
}

func reply(w http.ResponseWriter, v any, err error) {
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("Cache-Control", "no-store")
	if err != nil {
		w.WriteHeader(http.StatusBadRequest)
		v = map[string]string{"error": err.Error()}
	}
	json.NewEncoder(w).Encode(v)
}

func (s *server) gameAssets() *gameAssets {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.assets == nil {
		return &gameAssets{}
	}
	return s.assets
}

type replayJSON struct {
	Path    string `json:"path"`
	File    string `json:"file"`
	Tank    string `json:"tank"`
	Vehicle string `json:"vehicle"`
	Map     string `json:"map"`
	MapID   string `json:"mapId"`
	Player  string `json:"player"`
	When    int64  `json:"when"`
	Version string `json:"version"`
	Old     bool   `json:"old"`
}

type protonJSON struct {
	Path string `json:"path"`
	Name string `json:"name"`
}

type stateJSON struct {
	Error      string       `json:"error"`
	Hint       string       `json:"hint"`
	Version    string       `json:"version"`
	Replays    []replayJSON `json:"replays"`
	Found      config       `json:"found"`
	Manual     config       `json:"manual"`
	Protons    []protonJSON `json:"protons"`
	HasRuntime bool         `json:"hasRuntime"`
	Integrated bool         `json:"integrated"`
	Dialogs    bool         `json:"dialogs"`
	Busy       string       `json:"busy"`
	Aslain     bool         `json:"aslain"`
	Mod        string       `json:"mod"`
	ModVersion string       `json:"modVersion"`
	ModIcon    bool         `json:"modIcon"`
}

func (s *server) state() stateJSON {
	cfg := loadConfig()
	st, err := detect(cfg)
	out := stateJSON{
		Version: st.Version, Manual: cfg, Replays: []replayJSON{}, Protons: []protonJSON{},
		Found:      config{Game: st.Game, Prefix: st.Prefix, Proton: st.Proton},
		Integrated: integrated(), Dialogs: s.ui.kind != "", Aslain: st.hasAslain(),
	}
	if err != nil {
		out.Error, out.Hint = err.Error(), hint(err)
	}
	for _, d := range allProtons(st) {
		out.Protons = append(out.Protons, protonJSON{d, filepath.Base(d)})
	}
	out.HasRuntime = st.Proton != "" && findRuntime(st.Libraries, st.Proton) != ""

	s.mu.Lock()
	out.Busy = s.busy
	if key := st.Game + "|" + st.Version; st.Game != "" && key != s.key {
		s.key, s.assets = key, &gameAssets{game: st.Game}
	}
	s.mu.Unlock()
	if st.Game == "" {
		return out
	}
	out.Mod, out.ModVersion, out.ModIcon = st.modState(), modVersion, isFile(st.killIconPath())
	a := s.gameAssets()
	for _, r := range s.replays(st.replays()) {
		out.Replays = append(out.Replays, replayJSON{
			Path: r.Path, File: filepath.Base(r.Path), Tank: a.tankTitle(r.Vehicle), Vehicle: r.Vehicle,
			Map: r.Map, MapID: r.MapID, Player: r.Player, When: r.When.Unix(),
			Version: r.Version, Old: !samePatch(r.Version, st.Version),
		})
	}
	return out
}

// replays to listReplays z pamięcią, żeby odświeżanie nie czytało wszystkiego od nowa.
func (s *server) replays(dir string) []*replay {
	s.mu.Lock()
	defer s.mu.Unlock()
	return listReplays(dir, func(path string, st os.FileInfo) *replay {
		c, ok := s.cache[path]
		if !ok || !c.mod.Equal(st.ModTime()) || c.size != st.Size() {
			r, _ := readReplay(path)
			c = cached{st.ModTime(), st.Size(), r}
			s.cache[path] = c
		}
		return c.r
	})
}

// events informuje stronę o stanie gry, a nam mówi, że okno jest otwarte.
func (s *server) events(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "text/event-stream")
	rc := http.NewResponseController(w)
	ch := make(chan string, 8)
	s.mu.Lock()
	s.subs[ch] = true
	s.mu.Unlock()
	s.changed()
	defer func() {
		s.mu.Lock()
		delete(s.subs, ch)
		s.mu.Unlock()
		s.changed()
	}()
	fmt.Fprint(w, ": ok\n\n")
	rc.Flush()
	for {
		select {
		case <-r.Context().Done():
			return
		case msg := <-ch:
			fmt.Fprintf(w, "data: %s\n\n", msg)
			rc.Flush()
		}
	}
}

func (s *server) broadcast(v any) {
	b, _ := json.Marshal(v)
	s.mu.Lock()
	defer s.mu.Unlock()
	for ch := range s.subs {
		select {
		case ch <- string(b):
		default:
		}
	}
}

func (s *server) play(w http.ResponseWriter, r *http.Request) {
	var req struct{ Path string }
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		reply(w, nil, err)
		return
	}
	st, err := detect(loadConfig())
	if err == nil {
		_, err = checkReplay(req.Path)
	}
	if err != nil {
		reply(w, nil, err)
		return
	}
	s.start(w, "replay", func() error { return runReplay(st, req.Path) })
}

// start uruchamia zadanie w tle. Naraz działa tylko jedno, bo wszystkie
// korzystają z tego samego prefixu.
func (s *server) start(w http.ResponseWriter, what string, job func() error) {
	s.mu.Lock()
	if busy := s.busy; busy != "" {
		s.mu.Unlock()
		if busy == "replay" {
			reply(w, nil, errRunning)
		} else {
			reply(w, nil, errAslain)
		}
		return
	}
	s.busy = what
	s.mu.Unlock()
	reply(w, map[string]string{"busy": what}, nil)
	go func() {
		msg := map[string]string{"event": "stopped"}
		if err := job(); err != nil {
			msg["error"] = err.Error()
		}
		s.stage("")
		s.broadcast(msg)
		s.changed()
	}()
}

// stage zapisuje, co teraz robi zadanie w tle, i mówi o tym stronie.
func (s *server) stage(what string) {
	s.mu.Lock()
	s.busy = what
	s.mu.Unlock()
	if what != "" {
		s.broadcast(map[string]string{"event": "busy", "busy": what})
	}
}

// aslain pobiera, instaluje i otwiera Aslain's WoT Mod Manager.
func (s *server) aslain(w http.ResponseWriter, r *http.Request) {
	st, err := detect(loadConfig())
	if err == nil {
		err = checkAslain()
	}
	if err != nil {
		reply(w, nil, err)
		return
	}
	switch r.PathValue("action") {
	case "open":
		if !st.hasAslain() {
			reply(w, nil, errors.New("Aslain nie jest jeszcze zainstalowany."))
			return
		}
		s.start(w, "aslain", func() error { return st.runAslain(st.aslainPath()) })
	case "install":
		s.start(w, "download", func() error { return st.installAslain(s.stage) })
	case "file":
		p, _ := s.ui.openSetup(firstDir(filepath.Join(home(), "Downloads"), filepath.Join(home(), "Pobrane"), home()))
		if p == "" {
			reply(w, map[string]string{"busy": ""}, nil)
			return
		}
		if err := checkSetup(p); err != nil {
			reply(w, nil, err)
			return
		}
		s.start(w, "aslain", func() error { return st.runAslain(realPath(p)) })
	default:
		reply(w, nil, errors.New("nieznane polecenie"))
	}
}

func (s *server) saveSettings(w http.ResponseWriter, r *http.Request) {
	var c config
	if err := json.NewDecoder(r.Body).Decode(&c); err != nil {
		reply(w, nil, err)
		return
	}
	if err := c.normalize(); err != nil {
		reply(w, nil, err)
		return
	}
	reply(w, nil, c.save())
}

// mod instaluje, usuwa i ustawia mod do gry.
func (s *server) mod(w http.ResponseWriter, r *http.Request) {
	st, err := detect(loadConfig())
	if st.Game == "" {
		reply(w, nil, err)
		return
	}
	switch r.PathValue("action") {
	case "install":
		err = st.installMod()
	case "uninstall":
		err = st.uninstallMod()
	case "icon":
		err = nil
		if p, _ := s.ui.openImage(home()); p != "" {
			err = st.setKillIcon(p)
		}
	default:
		err = errors.New("nieznane polecenie")
	}
	reply(w, map[string]any{"mod": st.modState(), "modIcon": isFile(st.killIconPath())}, err)
}

// browse pokazuje systemowe okno wyboru pliku lub folderu.
func (s *server) browse(w http.ResponseWriter, r *http.Request) {
	st, _ := detect(loadConfig())
	var p string
	switch r.PathValue("what") {
	case "replay":
		p, _ = s.ui.openFile(firstDir(st.replays(), home()))
		if p != "" {
			rep, err := readReplay(p)
			if err != nil {
				reply(w, nil, err)
				return
			}
			reply(w, replayJSON{Path: p, Version: rep.Version, Old: !samePatch(rep.Version, st.Version)}, nil)
			return
		}
	case "game":
		p, _ = s.ui.openDir("Folder World of Tanks", firstDir(st.Game, home()))
	case "prefix":
		p, _ = s.ui.openDir("Folder prefixu Protona", firstDir(st.Prefix, st.Steam, home()))
	default:
		reply(w, nil, errors.New("nieznane okno"))
		return
	}
	reply(w, map[string]string{"path": p}, nil)
}

func firstDir(dirs ...string) string {
	for _, d := range dirs {
		if filepath.IsAbs(d) && isDir(d) {
			return d
		}
	}
	return "/"
}
