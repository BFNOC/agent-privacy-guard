package main

import (
	"bytes"
	"image"
	"image/draw"
	_ "image/jpeg"
	"image/png"
	"os"
	"regexp"
	"strings"
	"unicode"

	"github.com/BFNOC/agent-privacy-guard/internal/ppocr"
	"github.com/BFNOC/agent-privacy-guard/internal/redact"
)

func load(name string) []byte {
	b, err := os.ReadFile(modelDir + "/" + name)
	if err != nil {
		stop("OCR weights unavailable")
	}
	return b
}

// A hit blackens the complete OCR line/box and a margin. No source metadata
// or hidden alpha channel is passed through to the re-encoded PNG.
var labelsInImage = map[string]*regexp.Regexp{
	"PERSON":  regexp.MustCompile("姓名|教师|老师|班主任|联系人"),
	"SCHOOL":  regexp.MustCompile("学校|中学|小学|高中|幼儿园|校区|教育局|学号"),
	"ADDRESS": regexp.MustCompile("住址|地址"),
	"PHONE":   regexp.MustCompile("电话|手机"),
	"EMAIL":   regexp.MustCompile("邮箱|@"),
	"ID_CARD": regexp.MustCompile("身份证"),
}
var digitsInImage = regexp.MustCompile("[0-9]{6,}")

func imageHint(raw, normalized string, o redact.Options) bool {
	for kind, pattern := range labelsInImage {
		if o.Actions[kind] != redact.Warn && pattern.MatchString(normalized) {
			return true
		}
	}
	// Keep the fallback for imperfectly recognized personal numbers. Exclude
	// only spans known to be visible, even if another number shares the line.
	if !digitsInImage.MatchString(normalized) ||
		(o.Actions["PHONE"] == redact.Warn && o.Actions["ID_CARD"] == redact.Warn && o.Actions["BANK_CARD"] == redact.Warn) {
		return false
	}
	if len(o.Actions) == 0 {
		return true
	}
	rest := []byte(raw)
	for _, p := range redact.Places(raw, o) {
		if p.Hit.Action == redact.Warn {
			clear(rest[p.Start:p.End])
		}
	}
	return digitsInImage.MatchString(compact(string(rest)))
}

func compact(s string) string {
	return strings.Map(func(r rune) rune {
		if unicode.IsSpace(r) || unicode.Is(unicode.Cf, r) {
			return -1
		}
		if r >= 0xff01 && r <= 0xff5e {
			r -= 0xfee0
		}
		return unicode.ToLower(r)
	}, s)
}

type line struct {
	s   string
	box image.Rectangle
}

func lines(r *ppocr.Reader, p *image.RGBA) []line {
	raw, err := r.Read(p)
	if err != nil {
		stop("OCR failed")
	}
	var out []line
	n := 0
	for _, l := range raw {
		var s strings.Builder
		var b image.Rectangle
		for _, w := range l {
			if w.Space {
				s.WriteByte(' ')
			}
			s.WriteString(w.Text)
			b = b.Union(w.Box)
		}
		text := strings.TrimSpace(s.String())
		if text == "" {
			continue
		}
		if b.Empty() {
			stop("invalid OCR geometry")
		}
		n += len(text)
		if n > maxText || len(out) >= 400 {
			stop("too much recognized text")
		}
		out = append(out, line{text, b})
	}
	return out
}

func hits(ll []line, o redact.Options, requireAll bool) []bool {
	marked := make([]bool, len(ll))
	var all strings.Builder
	ends := make([]int, len(ll))
	for i, l := range ll {
		c := compact(l.s)
		marked[i] = imageHint(l.s, c, o) || redact.Preview(l.s, o) != l.s
		if !marked[i] && c != l.s {
			for _, hit := range cnPack([]string{c})[0] {
				if o.Actions[hit.Label] != redact.Warn {
					marked[i] = true
					break
				}
			}
		}
		all.WriteString(c)
		ends[i] = all.Len()
	}
	// Also protect dictionary terms split across adjacent recognition boxes.
	combined := all.String()
	for _, term := range o.Words {
		term = compact(term)
		if requireAll {
			// Never certify a match assembled from unrelated parts of the page.
			found := false
			for _, l := range ll {
				if term != "" && strings.Contains(compact(l.s), term) {
					found = true
					break
				}
			}
			if !found {
				stop("required term not recognized in a single OCR line")
			}
		}
		if len(term) == 0 {
			continue
		}
		for start := 0; start < len(combined); {
			n := strings.Index(combined[start:], term)
			if n < 0 {
				break
			}
			start += n
			for i, end := range ends {
				if end > start {
					marked[i] = true
				}
				if end >= start+len(term) {
					break
				}
			}
			start++
		}
	}
	return marked
}

// A draft is for a person to review before sending. It is returned even with nothing to mask,
// and its first byte says whether anything was.
func maskImage(r *ppocr.Reader, input []byte, o redact.Options, all, requireAll, draft bool) []byte {
	cfg, typ, err := image.DecodeConfig(bytes.NewReader(input))
	if err != nil || (typ != "png" && typ != "jpeg") {
		stop("expected PNG or JPEG")
	}
	if cfg.Width < 32 || cfg.Height < 32 || cfg.Width > 4096 || cfg.Height > 4096 || cfg.Width*cfg.Height > 8000000 {
		stop("unsupported dimensions")
	}
	src, _, err := image.Decode(bytes.NewReader(input))
	if err != nil {
		stop("invalid image")
	}
	p := image.NewRGBA(src.Bounds())
	draw.Draw(p, p.Bounds(), image.White, image.Point{}, draw.Src)
	draw.Draw(p, p.Bounds(), src, src.Bounds().Min, draw.Over)
	// Recheck on a copy erasing masked lines to white. Dense rows of black
	// bars can be detected as a new vertical text region by the recognizer.
	scan := image.NewRGBA(p.Bounds())
	copy(scan.Pix, p.Pix)
	count := 0
	for pass := 0; pass < 3; pass++ {
		ll := lines(r, scan)
		if len(ll) == 0 && pass == 0 && !draft {
			stop("no text recognized")
		}
		var m []bool
		if !all {
			m = hits(ll, o, requireAll && pass == 0)
		}
		var boxes []image.Rectangle
		for i, l := range ll {
			if !all && !m[i] {
				continue
			}
			b := l.box
			padX := max(6, b.Dy()/2)
			padY := max(3, b.Dy()/6)
			boxes = append(boxes, image.Rect(b.Min.X-padX, b.Min.Y-padY, b.Max.X+padX, b.Max.Y+padY).Intersect(p.Bounds()))
		}
		if len(boxes) == 0 {
			if count == 0 && !draft {
				stop("no target recognized; review locally or try cover")
			}
			var buf bytes.Buffer
			if draft {
				buf.WriteByte("01"[min(count, 1)])
			}
			if png.Encode(&buf, p) != nil {
				stop("encoding failed")
			}
			return buf.Bytes()
		}
		if pass == 2 {
			stop("text remains after two masking passes")
		}
		for _, b := range boxes {
			draw.Draw(p, b, image.Black, image.Point{}, draw.Src)
			draw.Draw(scan, b, image.White, image.Point{}, draw.Src)
		}
		count += len(boxes)
	}
	stop("image review failed")
	return nil
}
