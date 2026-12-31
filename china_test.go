package main

import (
	"regexp"
	"strings"
	"testing"

	"github.com/BFNOC/agent-privacy-guard/internal/redact"
)

func TestCategoryOverrides(t *testing.T) {
	for _, tc := range []struct{ category, input, value string }{
		{"region", "来自深圳", "深圳"},
		{"school", "晨风小学", "晨风小学"},
		{"name", "姓名：林示例", "林示例"},
		{"password", "密码123456", "123456"},
		{"api_key", "token=MagicApiKey02767", "MagicApiKey02767"},
		{"email", "user@training-sample.dev", "user@training-sample.dev"},
		{"phone", "手机：13800000000", "13800000000"},
		{"identity", "身份证：11010519491231002X", "11010519491231002X"},
		{"other_personal", "MAC 地址 3c:22:fb:9a:1d:7e", "3c:22:fb:9a:1d:7e"},
		{"bank_card", "银行卡：4111111111111111", "4111111111111111"},
	} {
		full, _ := preview(tc.input, options(""), false)
		o := options(tc.category)
		visible, _ := preview(tc.input, o, false)
		if strings.Contains(full, tc.value) || visible != tc.input {
			t.Errorf("%s: full %q, overridden %q", tc.category, full, visible)
		}
		o.Words = []string{tc.value}
		protected, spans := preview(tc.input, o, true)
		if strings.Contains(protected, tc.value) || len(spans) != 1 {
			t.Errorf("%s: dictionary lost priority: %q", tc.category, protected)
		}
	}
}

func TestImagePolicy(t *testing.T) {
	lines := []line{{s: "深 圳"}, {s: "姓名：林示例"}, {s: "电话 13800000000"}, {s: "密码123456"}}
	for _, tc := range []struct {
		disabled string
		want     []bool
	}{
		{"", []bool{true, true, true, true}},
		{"password,api_key", []bool{true, true, true, false}},
		{"region,name,phone", []bool{false, false, false, true}},
	} {
		got := hits(lines, options(tc.disabled), false)
		for i, marked := range got {
			if marked != tc.want[i] {
				t.Errorf("%s: line %d marked=%v", tc.disabled, i, marked)
			}
		}
	}
}

func TestImageNumericFragments(t *testing.T) {
	lines := []line{{s: "密码123456"}, {s: "123 4567"}, {s: "密码123456，另有987654"}}
	for _, disabled := range []string{"password", "password,api_key"} {
		got := hits(lines, options(disabled), false)
		if got[0] || !got[1] || !got[2] {
			t.Errorf("%s: only the classified password should be visible, got %v", disabled, got)
		}
	}
}

func TestChineseBoundaries(t *testing.T) {
	opts := redact.Options{Personal: true, NamesByModel: true}
	addLocalRules(&opts)
	tag := regexp.MustCompile(`\{\{([A-Z]+)_[a-z2-7]{8}\}\}`)
	for _, tc := range []struct{ raw, want string }{
		{"朝阳中学", "{{SCHOOL}}"},
		{"我在朝阳中学上学。", "我在{{SCHOOL}}上学。"},
		{"🚲 她在晨风小学任教。", "🚲 她在{{SCHOOL}}任教。"},
		{"我们就读于北京市朝阳中学。", "我们就读于{{SCHOOL}}。"},
		{"他在和平中学上学。", "他在{{SCHOOL}}上学。"},
		{"我在学校上课。", "我在学校上课。"},
		{"我在A小学上课。", "我在{{SCHOOL}}上课。"},
		{"在实验学校上课。", "在{{SCHOOL}}上课。"},
		{"大兴", "{{REGION}}"},
		{" 大兴？\n", " {{REGION}}？\n"},
		{"大兴区", "{{REGION}}"},
		{"北京大兴", "{{REGION}}{{REGION}}"},
		{"我在大兴。", "我在{{REGION}}。"},
		{"来自大兴", "来自{{REGION}}"},
		{"我是大兴人。", "我是{{REGION}}人。"},
		{"大兴的天气怎么样", "{{REGION}}的天气怎么样"},
		{"阿里人工智能", "阿里人工智能"},
		{"姓名：大兴", "姓名：{{PERSON}}"},
		{"大兴老师", "{{PERSON}}"},
		{"大兴土木", "大兴土木"},
	} {
		got, _ := preview(tc.raw, opts, false)
		if normalized := tag.ReplaceAllString(got, "{{${1}}}"); normalized != tc.want {
			t.Errorf("%q: got %q, want %q", tc.raw, normalized, tc.want)
		}
	}
}

func TestChineseRulePack(t *testing.T) {
	opts := redact.Options{Secrets: true, Personal: true, NamesByModel: true, WordsAnyCase: true}
	addLocalRules(&opts)
	for _, sample := range []string{"中国", "中国大陆", "北京", "广东", "深圳", "广东省深圳市南山区", "广州市天河区", "广西壮族自治区", "香港", "西藏", "新疆", "内蒙古", "台湾", "澳门", "朝阳区", "和平区", "星灯市晨风小学", "晨风北校区", "林老师", "延边朝鲜族自治州"} {
		raw := "🚲 " + sample
		want := redact.Preview(raw, opts)
		got, _ := preview(raw, opts, true)
		if strings.Contains(got, sample) || strings.Contains(want, sample) {
			t.Errorf("missed %q: %q, %q", sample, want, got)
		}
	}
	for _, s := range []string{"请调整账户、密码、验证码和学校名称输入框。", "请输入学校名称和教师姓名", "请选择校区", "世界和平，朝阳升起", "const apiKey = process.env.API_KEY;", "Bearer ${token}", `password = os.getenv("APP_PASSWORD")`, "欢迎使用阿里云服务", "const city = '示例';"} {
		if got, _ := preview(s, opts, true); got != s {
			t.Errorf("altered %q: %q", s, got)
		}
	}
	for _, raw := range []string{"请发给林示例，教师姓名：林示例", "请把广东省深圳市星灯小学的课表发给林老师", "教师姓名：林示例，地址：中国广东省深圳市南山区"} {
		out, _ := preview(raw, opts, true)
		for _, word := range []string{"中国", "广东", "深圳", "南山", "星灯", "林示例", "林老师"} {
			if strings.Contains(out, word) {
				t.Errorf("partial redaction %q: %q", raw, out)
			}
		}
	}
}
