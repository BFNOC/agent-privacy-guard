package main

import (
	_ "embed"
	"regexp"
	"strings"
	"unicode/utf8"

	"github.com/BFNOC/agent-privacy-guard/internal/redact"
)

// Public administrative names only. Personal dictionaries stay per request.
//
//go:embed regions.txt
var publicNames string

var regions = func() map[rune][]string {
	index := map[rune][]string{}
	for name := range strings.Lines(publicNames) {
		first, _ := utf8.DecodeRuneInString(name)
		index[first] = append(index[first], strings.TrimSpace(name))
	}
	return index
}()

// Retain the bounded Chinese school and teacher protections in the Magpie
// rule pack. Match names, not UI labels or source identifiers.
var school = regexp.MustCompile(`[\p{Han}A-Za-z0-9·]{2,36}?(高级中学|初级中学|中学校|实验学校|中心小学|中学|小学|幼儿园|学校|教育局|大学|学院|校区)`)
var intro = regexp.MustCompile(`^(?:地点是|地址是|请|帮我|麻烦|核对|检查|查一下|导入|处理|把|将|比较|给|和|与|及|发给|通知)+`)
var schoolLead = regexp.MustCompile(`^(?:[我你他她]们?)?(?:在|就读于|毕业于|任教于)`)
var schoolUI = regexp.MustCompile(`(?:和|与|或|选择|填写|输入|修改|调整|添加|切换|删除|查询|所在|所属)(?:学校|校区|大学|学院)$`)
var teacher = regexp.MustCompile(`[\p{Han}]{1,4}老师`)
var named = regexp.MustCompile(`(?:教师姓名|学生姓名|姓名|班主任|任课教师|教师|老师)[ \t]*[：:=][ \t]*([\p{Han}·]{2,8})`)
var ambiguous = map[string]bool{"大兴": true, "朝阳": true, "开封": true, "日照": true, "大同": true, "白银": true, "安康": true, "普洱": true, "阿里": true, "长治": true, "中山": true, "大理": true, "海口": true, "玉树": true, "通化": true, "红河": true}
var placePrefix = regexp.MustCompile(`(?:[在到住去省市区县]|地址|位置|城市|地区|籍贯|来自|所在地|目的地|区域|地点)[：:= \t]*$`)
var placeSuffix = regexp.MustCompile(`^(?:地区|的?(?:天气|气温)|人(?:$|[\s，。！？、,.!?]))`)

func placeText(s string) string {
	return strings.TrimSpace(strings.TrimRight(strings.TrimSpace(s), "。！？.!?"))
}

func placeContext(s, trimmed string, start, end int) bool {
	return trimmed == s[start:end] ||
		placePrefix.MatchString(s[max(0, start-64):start]) ||
		placeSuffix.MatchString(s[end:])
}

// Magpie resolves equal spans in detector order, with the model before
// plugins. Defer only a person prediction that the region rule covers.
func preferRegion(s, trimmed string, start, end int) bool {
	if start < 0 || start >= end || end > len(s) || !placeContext(s, trimmed, start, end) {
		return false
	}
	first, _ := utf8.DecodeRuneInString(s[start:])
	for _, name := range regions[first] {
		if name == s[start:end] {
			return true
		}
	}
	return false
}

func cnPack(texts []string) [][]redact.Found {
	result := make([][]redact.Found, len(texts))
	for i, s := range texts {
		add := func(a, b int, kind string) {
			result[i] = append(result[i], redact.Found{Start: a, End: b, Label: kind, Score: 1})
		}
		trimmed := placeText(s)
		end := -1
		for j, r := range s {
			if j < end {
				continue
			}
			for _, name := range regions[r] {
				if !strings.HasPrefix(s[j:], name) {
					continue
				}
				k := j + len(name)
				if ambiguous[name] && j != end && !placeContext(s, trimmed, j, k) {
					continue
				}
				add(j, k, "REGION")
				end = k
				break
			}
		}
		for _, m := range school.FindAllStringSubmatchIndex(s, -1) {
			a, b := m[0], m[1]
			if schoolUI.MatchString(s[a:b]) {
				continue
			}
			if pre := intro.FindString(s[a:b]); utf8.RuneCountInString(s[a+len(pre):b]) >= 4 {
				a += len(pre)
			}
			if lead := schoolLead.FindString(s[a:b]); lead != "" {
				a += len(lead)
				// Skip a bare school type ("我在学校") but still mask
				// short names ("我在A小学") and compounds ("实验学校").
				if a == m[2] && utf8.RuneCountInString(s[a:b]) < 4 {
					continue
				}
			}
			add(a, b, "SCHOOL")
		}
		// A labelled name can recur before the label in the same prompt.
		// Search a bounded set of byte lengths, never retain names across calls.
		declared := map[string]bool{}
		for _, m := range named.FindAllStringSubmatchIndex(s, -1) {
			value := s[m[2]:m[3]]
			if !strings.HasPrefix(value, "请输入") && !strings.HasPrefix(value, "请选择") {
				declared[value] = true
			}
		}
		if len(declared) > 0 {
			for j := range s {
				for n := min(32, len(s)-j); n >= 6; n-- {
					if declared[s[j:j+n]] {
						add(j, j+n, "PERSON")
						break
					}
				}
			}
		}
		for _, m := range teacher.FindAllStringIndex(s, -1) {
			a, b := m[0], m[1]
			if n := strings.LastIndexAny(s[a:b-len("老师")], "给和找问请的是向与由叫让、"); n >= 0 {
				_, size := utf8.DecodeRuneInString(s[a+n:])
				a += n + size
			}
			if a+len("老师") < b {
				add(a, b, "PERSON")
			}
		}
	}
	return result
}

func addLocalRules(o *redact.Options) {
	const cat = "plugin:apg:cn"
	o.CatOn = map[string]bool{cat: true}
	kinds := map[string]redact.PluginKind{}
	for _, kind := range []string{"REGION", "SCHOOL", "PERSON"} {
		k := redact.PluginKind{Kind: kind, Cat: cat}
		o.PluginKinds = append(o.PluginKinds, k)
		kinds[kind] = k
	}
	o.ExtraModels = []redact.PluginModel{{Model: cnPack, Kinds: kinds}}
}
