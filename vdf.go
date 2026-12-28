package main

import (
	"os"
	"strings"
)

// vdf to węzeł tekstowego formatu Valve (libraryfolders.vdf, config.vdf, *.acf).
// Klucze są sprowadzane do małych liter, bo Steam bywa w tym niekonsekwentny.
type vdf struct {
	val  string
	kids map[string]*vdf
	keys []string // oryginalna pisownia i kolejność
}

// get schodzi po ścieżce kluczy; na brakującym węźle zwraca pusty, nigdy nil.
func (n *vdf) get(path ...string) *vdf {
	for _, k := range path {
		if n == nil {
			break
		}
		n = n.kids[strings.ToLower(k)]
	}
	if n == nil {
		return &vdf{}
	}
	return n
}

func readVDF(path string) *vdf {
	b, err := os.ReadFile(path)
	if err != nil {
		return &vdf{}
	}
	return parseVDF(string(b))
}

func parseVDF(s string) *vdf {
	pos := 0
	// next zwraca token i informację, czy był to napis (a nie nawias).
	next := func() (tok string, str, ok bool) {
		for pos < len(s) {
			c := s[pos]
			switch {
			case c == ' ' || c == '\t' || c == '\r' || c == '\n':
				pos++
			case c == '/' && strings.HasPrefix(s[pos:], "//"), c == '[':
				for pos < len(s) && s[pos] != '\n' {
					pos++
				}
			case c == '{' || c == '}':
				pos++
				return string(c), false, true
			case c == '"':
				pos++
				var b strings.Builder
				for pos < len(s) && s[pos] != '"' {
					if s[pos] == '\\' && pos+1 < len(s) {
						pos++
					}
					b.WriteByte(s[pos])
					pos++
				}
				pos++
				return b.String(), true, true
			default:
				start := pos
				for pos < len(s) && !strings.ContainsRune(" \t\r\n{}\"", rune(s[pos])) {
					pos++
				}
				return s[start:pos], true, true
			}
		}
		return "", false, false
	}
	var block func() *vdf
	block = func() *vdf {
		n := &vdf{kids: map[string]*vdf{}}
		for {
			key, str, ok := next()
			if !ok || !str {
				return n // koniec pliku albo '}'
			}
			val, str, ok := next()
			if !ok {
				return n
			}
			child := &vdf{val: val}
			if !str {
				if val != "{" {
					return n
				}
				child = block()
			}
			if _, dup := n.kids[strings.ToLower(key)]; !dup {
				n.keys = append(n.keys, key)
			}
			n.kids[strings.ToLower(key)] = child
		}
	}
	return block()
}
