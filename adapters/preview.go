// This file is staged inside Magpie's redact package at build time.
package redact

import (
	"crypto/rand"
	"encoding/base32"
	"strings"
)

// RequestPreview uses the same detection path as Preview, but keeps no
// process-wide pseudonym for an input. Repeats within one text still agree.
func RequestPreview(s string, o Options) string {
	out, _ := PreviewChecked(s, o)
	return out
}

// Keep generated labels separate from text supplied by the caller.
func PreviewChecked(s string, o Options) (string, string) {
	type item struct{ kind, value string }
	seen := make(map[item]string)
	put := func(kind, value string) string {
		k := item{kind, value}
		if tag, ok := seen[k]; ok {
			return tag
		}
		var nonce [5]byte
		rand.Read(nonce[:])
		tag := "{{" + kind + "_" + strings.ToLower(base32.StdEncoding.EncodeToString(nonce[:])) + "}}"
		seen[k] = tag
		return tag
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
	return out, check
}
