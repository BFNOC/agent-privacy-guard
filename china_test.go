package main

import (
	"github.com/BFNOC/agent-privacy-guard/internal/redact"
	"strings"
	"testing"
)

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
