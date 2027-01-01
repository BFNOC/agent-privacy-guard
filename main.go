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
	"sync"
	"unicode/utf8"

	"github.com/BFNOC/agent-privacy-guard/internal/pii/guard"
	"github.com/BFNOC/agent-privacy-guard/internal/ppocr"
	"github.com/BFNOC/agent-privacy-guard/internal/redact"
)

//go:embed models.lock.json
var manifest []byte

const modelDir = "/models"
const maxText = 64 << 10
const maxImage = 16 << 20

type filterError string

func stop(why string) { panic(filterError(why)) }

func fail(why string) {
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
		if imageMode != (f.File == "det.onnx" || strings.HasPrefix(f.File, "rec.")) {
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

func dictionary(data []byte) []string {
	s := strings.TrimPrefix(checkedText(data), "\uFEFF")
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
			trimmed := placeText(t)
			for _, sp := range m.Find(t) {
				if sp.Score < guard.MinScore {
					continue
				}
				if sp.Label == "private_person" && preferRegion(t, trimmed, sp.Start, sp.End) {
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

// Each model is initialized at most once per process, including on first
// concurrent use. Text requests never have to wait for OCR to initialize.
var textModel = sync.OnceValue(func() *guard.Model {
	verify(false)
	model, err := guard.Load(modelDir)
	if err != nil {
		stop("AstrLink unavailable")
	}
	return model
})
var imageModel = sync.OnceValue(func() *ppocr.Reader {
	verify(true)
	r, err := ppocr.New(load("det.onnx"), load("rec.onnx"), load("rec.yml"))
	if err != nil {
		stop("PP-OCR unavailable")
	}
	return r
})

// Keep the detector active for overlapping categories and dictionary terms.
// Warn is Magpie's per-kind pass-through action, applied before replacement.
var categories = map[string][]string{
	"region": {"REGION"}, "address": {"ADDRESS"}, "school": {"SCHOOL"}, "name": {"PERSON"},
	"identity": {"ID_CARD", "SSN", "PASSPORT"}, "bank_card": {"BANK_CARD", "IBAN", "ACCOUNT"},
	"phone": {"PHONE"}, "email": {"EMAIL"}, "password": {"PASSWORD"},
	"api_key": {"API_KEY", "TOKEN", "SECRET"}, "other_personal": {"BIRTHDAY", "MAC", "SERIAL"},
}

func options(disabled string) redact.Options {
	opts := redact.Options{Secrets: true, Personal: true, WordsAnyCase: true, MinScore: guard.MinScore, NamesByModel: true}
	addLocalRules(&opts)
	if disabled != "" {
		opts.Actions = map[string]string{}
		for _, category := range strings.Split(disabled, ",") {
			kinds, ok := categories[category]
			if !ok {
				stop("invalid masking settings")
			}
			for _, kind := range kinds {
				opts.Actions[kind] = redact.Warn
			}
		}
	}
	return opts
}

func process(mode byte, list, data []byte, disabled string) (out []byte, failure string) {
	defer func() {
		if e := recover(); e != nil {
			out, failure = nil, "processing failed"
			if reason, ok := e.(filterError); ok {
				failure = string(reason)
			}
		}
	}()
	opts := options(disabled)
	if len(list) > 0 {
		opts.Words = dictionary(list)
	}
	if mode == 'N' {
		return nativeRows(data, opts), ""
	}
	if mode != 'C' {
		opts.Model = classifier(textModel())
	}
	if mode != 'T' {
		return maskImage(imageModel(), data, opts, mode == 'C', mode == 'S', mode == 'P'), ""
	}
	raw := checkedText(data)
	if strings.TrimSpace(raw) == "" {
		stop("empty text")
	}
	result, _ := preview(raw, opts, false)
	return []byte(result), ""
}

func preview(raw string, opts redact.Options, native bool) (string, []redact.TermSpan) {
	result, check, spans := redact.PreviewChecked(raw, opts, native)
	check = strings.ToLower(check)
	for _, term := range opts.Words {
		if strings.Contains(check, strings.ToLower(term)) {
			stop("dictionary item remains in output")
		}
	}
	return result, spans
}

// Local plugin protocol. Only new messages use inference. Rechecking history
// uses Magpie rules, without running inference again or storing old messages.
func nativeRows(data []byte, opts redact.Options) []byte {
	var request struct {
		Texts []string
		Model bool
	}
	if !utf8.Valid(data) || json.Unmarshal(data, &request) != nil || len(request.Texts) > 8192 {
		stop("invalid native request")
	}
	limit := 2 << 20
	if request.Model {
		limit = maxText
		opts.Model = classifier(textModel())
	}
	rows := make([][2]any, 0, len(request.Texts))
	for _, text := range request.Texts {
		limit -= len(text)
		if limit < 0 || strings.ContainsRune(text, 0) {
			stop("invalid native request")
		}
		result, spans := preview(text, opts, true)
		rows = append(rows, [2]any{result, spans})
	}
	out, err := json.Marshal(rows)
	if err != nil {
		stop("invalid native result")
	}
	return out
}

func main() {
	defer func() {
		if e := recover(); e != nil {
			if reason, ok := e.(filterError); ok {
				fail(string(reason))
			}
			fail("processing failed")
		}
	}()
	redact.SetKeyPath("")
	if len(os.Args) == 6 && os.Args[1] == "serve" {
		serve(os.Args[2:])
		return
	}
	if len(os.Args) == 2 && os.Args[1] == "pipe" {
		if !exchange(os.Stdin, os.Stdout, nil) {
			fail("invalid frame")
		}
		return
	}
	// Keep the original direct container entry point for scripts.
	if len(os.Args) < 2 || len(os.Args) > 3 {
		fail("expected text, image or cover")
	}
	mode := map[string]byte{"text": 'T', "image": 'I', "cover": 'C'}[os.Args[1]]
	if mode == 0 {
		fail("invalid mode")
	}
	var words []byte
	if len(os.Args) == 3 {
		if os.Args[2] == "--require-all" && mode == 'I' {
			mode = 'S'
		} else if os.Args[2] != "--words" {
			fail("invalid option")
		}
		f, err := os.Open("/words.txt")
		if err != nil {
			fail("cannot open dictionary")
		}
		words = read(f, maxWords)
		f.Close()
	}
	limit := maxImage
	if mode == 'T' {
		limit = maxText
	}
	result, problem := process(mode, words, read(os.Stdin, limit), "")
	if problem != "" {
		fail(problem)
	}
	if _, err := os.Stdout.Write(result); err != nil {
		fail("output failed")
	}
}
