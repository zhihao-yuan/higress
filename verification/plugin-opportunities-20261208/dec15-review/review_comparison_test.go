package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"github.com/tidwall/gjson"
	"os"
	"testing"
)

type reviewFixture struct {
	Name                  string
	Body                  json.RawMessage
	Text                  *string
	Multimodal, Anthropic bool
}

func reviewFixtures(t testing.TB) []reviewFixture {
	t.Helper()
	raw, err := os.ReadFile("review-fixtures.json")
	if err != nil {
		t.Fatal(err)
	}
	var fixtures []reviewFixture
	if err = json.Unmarshal(raw, &fixtures); err != nil {
		t.Fatal(err)
	}
	// Compact without decoding numbers through float64.
	for i := range fixtures {
		var compact bytes.Buffer
		if err := json.Compact(&compact, fixtures[i].Body); err != nil {
			t.Fatal(err)
		}
		fixtures[i].Body = compact.Bytes()
	}
	return fixtures
}

var reviewCandidates = []struct {
	name    string
	extract func([]byte) extractResult
}{
	{"baseline", extractPromptText}, {"field_reuse", reuseextractPromptText}, {"builder_grow", growextractPromptText}, {"combined", combinedextractPromptText},
}

func TestReviewEquivalence(t *testing.T) {
	if err := initEncoder(); err != nil {
		t.Fatal(err)
	}
	for _, f := range reviewFixtures(t) {
		t.Run(f.Name, func(t *testing.T) {
			baseline := extractPromptText(f.Body)
			if baseline.HasMultimodal != f.Multimodal || hasAnthropicSpecificFields(f.Body) != f.Anthropic {
				t.Fatalf("unexpected baseline: %+v", baseline)
			}
			if f.Text != nil && baseline.Text != *f.Text {
				t.Fatalf("baseline text: %q want %q", baseline.Text, *f.Text)
			}
			fields := reviewFields{body: f.Body, messages: gjson.GetBytes(f.Body, "messages"), tools: gjson.GetBytes(f.Body, "tools")}
			if reusehasAnthropicSpecificFields(fields) != f.Anthropic || combinedhasAnthropicSpecificFields(fields) != f.Anthropic || growhasAnthropicSpecificFields(f.Body) != f.Anthropic {
				t.Fatal("protocol changed")
			}
			tokens := CountTokens(baseline.Text)
			for _, c := range reviewCandidates {
				got := c.extract(f.Body)
				if got != baseline || CountTokens(got.Text) != tokens {
					t.Fatalf("%s differs", c.name)
				}
				for _, limit := range []int{tokens - 1, tokens, tokens + 1} {
					before := !baseline.HasMultimodal && tokens > limit
					after := !got.HasMultimodal && CountTokens(got.Text) > limit
					if before != after {
						t.Fatalf("%s decision changed", c.name)
					}
				}
			}
			t.Logf("bytes=%d text=%q tokens=%d multimodal=%v anthropic=%v", len(f.Body), baseline.Text, tokens, f.Multimodal, f.Anthropic)
		})
	}
}

var reviewObserved extractResult

func BenchmarkReviewComparison(b *testing.B) {
	for _, f := range reviewFixtures(b) {
		if f.Name != "plain-2" && f.Name != "plain-16" && f.Name != "plain-48" {
			continue
		}
		for _, c := range reviewCandidates {
			b.Run(fmt.Sprintf("%s_%d_bytes/%s", f.Name, len(f.Body), c.name), func(b *testing.B) {
				b.ReportAllocs()
				for i := 0; i < b.N; i++ {
					reviewObserved = c.extract(f.Body)
				}
			})
		}
	}
}
