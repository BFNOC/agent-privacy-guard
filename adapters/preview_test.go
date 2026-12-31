// Run inside the staged Magpie redact package at build time.
package redact

import (
	"regexp"
	"strings"
	"testing"
)

func TestPasswordAndKeys(t *testing.T) {
	const value = "aBx3WUv8!6c4"
	// Same literal under both labels, with a duplicate generic model hit.
	raw := "DB_PASSWORD=" + value + " token=" + value
	model := func(texts []string) [][]Found {
		return [][]Found{{
			{Start: len("DB_PASSWORD="), End: len("DB_PASSWORD=" + value), Label: "secret", Score: .99},
			{Start: len(raw) - len(value), End: len(raw), Label: "secret", Score: .99},
		}}
	}
	for _, tc := range []struct {
		unmask      string
		pass, token bool
	}{
		{"", false, false},
		{"PASSWORD", true, false},
		{"SECRET", false, true},
	} {
		o := Options{Secrets: true, Model: model, Actions: map[string]string{}}
		if tc.unmask != "" {
			o.Actions[tc.unmask] = Warn
		}
		got, _, _ := PreviewChecked(raw, o, true)
		if strings.Contains(got, "DB_PASSWORD="+value) != tc.pass || strings.Contains(got, "token="+value) != tc.token {
			t.Errorf("unmask %q: %s", tc.unmask, got)
		}
	}
}

func TestPreviewParity(t *testing.T) {
	// Only ignore the random per-request suffix. The type and position of
	// every hit, and every other byte, must agree with Magpie's Preview.
	tag := regexp.MustCompile(`(\{\{[A-Z0-9_]+_)[a-z2-7]{8}\}\}`)
	canonical := func(s string) string { return tag.ReplaceAllString(s, "${1}}}") }
	model := func(texts []string) [][]Found {
		rows := make([][]Found, len(texts))
		for i, s := range texts {
			if j := strings.Index(s, "Jane Archer"); j != -1 {
				rows[i] = []Found{{Start: j, End: j + len("Jane Archer"), Label: "private_person", Score: .99}}
			}
		}
		return rows
	}
	for _, m := range []Model{nil, model} {
		opts := Options{Secrets: true, Personal: true, NamesByModel: true, Model: m,
			Words: []string{"青柠松塔", "青柠", "SyntheticTerm"}, WordsAnyCase: true}
		for _, raw := range []string{
			"const apiKey = process.env.API_KEY;", "Bearer ${token}", `password = os.getenv("APP_PASSWORD")`,
			`<input type="password" autocomplete="one-time-code">`, "账户 密码 验证码 获取验证码",
			"user@example.test", "user@training-sample.dev 13800000000", "password=demo-test-value",
			"🚲 青柠松塔 青柠 青柠松塔 syntheTICterm", "I am Jane Archer, please call me.",
			"ip=203.0.113.11", "https://demo:synthetic@training-sample.dev/login",
			"{{TERM_abcdefgh}} user@training-sample.dev {{TEMP_abcdefghijklmnop}}",
		} {
			want := Preview(raw, opts)
			for _, native := range []bool{false, true} {
				got, _, spans := PreviewChecked(raw, opts, native)
				if canonical(got) != canonical(want) {
					t.Fatalf("input %q, got %q, Magpie %q", raw, got, want)
				}
				if strings.HasPrefix(raw, "🚲") && native {
					if len(spans) != 4 || spans[0].Start != 2 || spans[0].Length != 4 ||
						spans[0].Tag != spans[2].Tag || spans[0].Tag == spans[1].Tag {
						t.Fatalf("incorrect word spans: %+v", spans)
					}
				}
			}
		}
	}
}
