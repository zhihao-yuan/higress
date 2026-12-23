package main

import (
	"encoding/json"
	"fmt"
	"os"
	"testing"
)

type fixture struct {
	Name                  string
	Body                  json.RawMessage
	Text                  *string
	Multimodal, Anthropic bool
}

func loadFixtures(t testing.TB) []fixture {
	t.Helper()
	data, err := os.ReadFile("fixtures.json")
	if err != nil {
		t.Fatal(err)
	}
	var fixtures []fixture
	if err := json.Unmarshal(data, &fixtures); err != nil {
		t.Fatal(err)
	}
	return fixtures
}

func TestExtractionEquivalence(t *testing.T) {
	if encoder == nil {
		t.Fatal("tokenizer not initialized")
	}
	for _, f := range loadFixtures(t) {
		t.Run(f.Name, func(t *testing.T) {
			old, new := baselineExtractPromptText(f.Body), extractPromptText(f.Body)
			fields := readPromptFields(f.Body)
			if baselineHasAnthropicSpecificFields(f.Body) != f.Anthropic || fields.hasAnthropicSpecificFields() != f.Anthropic {
				t.Fatal("protocol selection differs from fixture")
			}
			if old != new || new.HasMultimodal != f.Multimodal || (f.Text != nil && new.Text != *f.Text) {
				t.Fatalf("extraction mismatch: baseline len=%d, fixed len=%d, baseline multimodal=%t, fixed multimodal=%t", len(old.Text), len(new.Text), old.HasMultimodal, new.HasMultimodal)
			}
			oldTokens, newTokens := CountTokens(old.Text), CountTokens(new.Text)
			if oldTokens != newTokens {
				t.Fatalf("token count changed: %d to %d", oldTokens, newTokens)
			}
			for _, limit := range []int{oldTokens - 1, oldTokens, oldTokens + 1} {
				before := !old.HasMultimodal && oldTokens > limit
				after := !new.HasMultimodal && newTokens > limit
				if before != after {
					t.Fatalf("threshold decision changed at %d", limit)
				}
			}
			t.Logf("body=%d text=%d tokens=%d multimodal=%t anthropic=%t", len(f.Body), len(new.Text), newTokens, new.HasMultimodal, f.Anthropic)
		})
	}
}

var benchmarkResult extractResult

func BenchmarkExtract(b *testing.B) {
	for _, f := range loadFixtures(b) {
		for _, variant := range []struct {
			name string
			run  func([]byte) extractResult
		}{{"baseline", baselineExtractPromptText}, {"fixed", extractPromptText}} {
			b.Run(fmt.Sprintf("%s_%d_bytes/%s", f.Name, len(f.Body), variant.name), func(b *testing.B) {
				b.ReportAllocs()
				for i := 0; i < b.N; i++ {
					benchmarkResult = variant.run(f.Body)
				}
			})
		}
	}
}
