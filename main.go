// One-way, offline document filter. No gateway, history, API key or model endpoint.
package main

import (
	"bytes"
	"crypto/sha256"
	_ "embed"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"strings"
	"unicode/utf8"

	"github.com/BFNOC/agent-privacy-guard/internal/pii/guard"
	"github.com/BFNOC/agent-privacy-guard/internal/redact"
)

//go:embed models.lock.json
var manifest []byte

const modelDir = "/models"
const maxText = 64 << 10
const maxImage = 16 << 20

func stop(why string) {
	fmt.Fprintln(os.Stderr, "offline filter:", why)
	os.Exit(2)
}

func verify(imageMode bool) {
	var files []struct {
		File, SHA256 string
		Size         int
	}
	if json.Unmarshal(manifest, &files) != nil || len(files) != 6 {
		stop("invalid model manifest")
	}
	for _, f := range files {
		if !imageMode && (f.File == "det.onnx" || strings.HasPrefix(f.File, "rec.")) {
			continue
		}
		data, err := os.ReadFile(modelDir + "/" + f.File)
		if err != nil || len(data) != f.Size || fmt.Sprintf("%x", sha256.Sum256(data)) != f.SHA256 {
			stop("model checksum mismatch")
		}
	}
}

func checkedText(b []byte) string {
	if !utf8.Valid(b) || bytes.IndexByte(b, 0) >= 0 {
		stop("expected UTF-8 text")
	}
	return string(b)
}

func read(r io.Reader, limit int) []byte {
	b, e := io.ReadAll(io.LimitReader(r, int64(limit)+1))
	if e != nil || len(b) == 0 || len(b) > limit {
		stop("invalid input or size limit exceeded")
	}
	return b
}

func dictionary() []string {
	f, err := os.Open("/words.txt")
	if err != nil {
		stop("cannot open dictionary")
	}
	defer f.Close()
	s := strings.TrimPrefix(checkedText(read(f, 256<<10)), "\uFEFF")
	var words []string
	for _, line := range strings.Split(s, "\n") {
		line = strings.TrimSpace(line)
		if line != "" && !strings.HasPrefix(line, "#") {
			words = append(words, line)
		}
	}
	if len(words) == 0 || len(words) > 4096 {
		stop("invalid dictionary")
	}
	return words
}

// Labels follow internal/pii/astrlink.go at the pinned upstream revision.
var labels = map[string]string{
	"phone": "private_phone", "email": "private_email", "account": "account_number",
	"payment_card": "account_number", "common_secret": "secret", "url": "private_url",
}

func classifier(m *guard.Model) redact.Model {
	return func(texts []string) [][]redact.Found {
		out := make([][]redact.Found, len(texts))
		for i, t := range texts {
			for _, sp := range m.Find(t) {
				if sp.Score < guard.MinScore {
					continue
				}
				name := sp.Label
				if renamed, ok := labels[name]; ok {
					name = renamed
				}
				out[i] = append(out[i], redact.Found{Start: sp.Start, End: sp.End, Label: name, Score: sp.Score})
			}
		}
		return out
	}
}

func main() {
	defer func() {
		if recover() != nil {
			stop("processing failed")
		}
	}()
	if len(os.Args) < 2 || len(os.Args) > 3 {
		stop("expected text, image or cover")
	}
	mode := os.Args[1]
	if mode != "text" && mode != "image" && mode != "cover" {
		stop("invalid mode")
	}
	opts := redact.Options{Secrets: true, Personal: true, MinScore: guard.MinScore, NamesByModel: true}
	required := len(os.Args) == 3 && os.Args[2] == "--require-all" && mode == "image"
	if len(os.Args) == 3 {
		if !required && os.Args[2] != "--words" {
			stop("invalid option")
		}
		opts.Words = dictionary()
	}
	limit := maxImage
	if mode == "text" {
		limit = maxText
	}
	data := read(os.Stdin, limit)
	verify(mode != "text")
	redact.SetKeyPath("")
	if mode != "cover" {
		model, err := guard.Load(modelDir)
		if err != nil {
			stop("AstrLink unavailable")
		}
		defer model.Close()
		opts.Model = classifier(model)
	}
	var result []byte
	if mode == "text" {
		raw := checkedText(data)
		if strings.TrimSpace(raw) == "" {
			stop("empty text")
		}
		out := redact.Preview(raw, opts)
		for _, term := range opts.Words {
			if strings.Contains(out, term) {
				stop("dictionary item remains in output")
			}
		}
		result = []byte(out)
	} else {
		result = maskImage(data, opts, mode == "cover", required)
	}
	if _, err := os.Stdout.Write(result); err != nil {
		stop("output failed")
	}
}
