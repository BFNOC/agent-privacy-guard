// Staged inside Magpie's redact package. Share Preview's detectors and apply
// per-request masking choices before it resolves overlapping matches.
package redact

import (
	"crypto/rand"
	"encoding/base32"
	"strings"
	"unicode/utf8"
)

// TermSpan never contains plaintext. Offsets are Unicode code points, as
// consumed by the native terminal renderer (Array.from) and Python.
type TermSpan struct {
	Tag           string
	Start, Length int
}

// Magpie calls a password in a URL or after 密码 PASSWORD, but an assignment
// such as DB_PASSWORD=... and overlapping model hits can both be SECRET.
// Use its own label parser. Leave explicit API_KEY and TOKEN matches intact.
func apgCategories(s string, found []span, o Options) []span {
	if o.Actions["PASSWORD"] == o.Actions["SECRET"] {
		return found
	}
	passwords := make(map[int]bool)
	for _, f := range found {
		if f.kind == "PASSWORD" {
			passwords[f.start] = true
		}
	}
	for i, f := range found {
		if f.kind == "SECRET" {
			kind, _, _ := labelBefore(s, f.start)
			if passwords[f.start] || kind == password {
				found[i].kind = "PASSWORD"
			}
		}
	}
	return found
}

func PreviewChecked(s string, o Options, native bool) (string, string, []TermSpan) {
	type item struct{ kind, value string }
	seen := make(map[item]string)
	upstream := o.previewPut()
	put := func(kind, value string) string {
		k := item{kind, value}
		if tag, ok := seen[k]; ok {
			return tag
		}
		// Preserve the upstream non-placeholder renderings.
		if kind == "USERNAME" || kind == "IP" {
			if v := upstream(kind, value); !strings.HasPrefix(v, "{{") {
				return v
			}
		}
		var nonce [5]byte
		rand.Read(nonce[:])
		tag := "{{" + kind + "_" + strings.ToLower(base32.StdEncoding.EncodeToString(nonce[:])) + "}}"
		seen[k] = tag
		return tag
	}
	var terms []TermSpan
	if native && len(o.Words) != 0 {
		last, offset := 0, 0
		o.at = func(start, end int, h Hit) {
			if h.By != ByWord || h.Kind != "TERM" || h.Action == Warn {
				return
			}
			offset += utf8.RuneCountInString(s[last:start])
			last = start
			terms = append(terms, TermSpan{h.Placeholder, offset, utf8.RuneCountInString(s[start:end])})
		}
	}
	out, _ := mask(s, withModel(o, []string{s}), put, false)
	check := out
	if len(o.Words) > 0 {
		var pairs []string
		for _, tag := range seen {
			if !strings.Contains(s, tag) {
				pairs = append(pairs, tag, "\x00")
			}
		}
		if len(pairs) > 0 {
			check = strings.NewReplacer(pairs...).Replace(out)
		}
	}
	return out, check, terms
}
