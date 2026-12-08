package main

import (
	"encoding/json"
	"fmt"
	"strings"
	"testing"
)

var observedPrompt extractResult
var observedAnthropic bool

func BenchmarkExplorePromptExtraction(b *testing.B) {
	for _, count := range []int{2, 16, 48} {
		messages := make([]map[string]string, count)
		for i := range messages {
			messages[i] = map[string]string{
				"role": []string{"user", "assistant"}[i%2],
				"content": strings.Repeat("Compare the support request and summarize the next steps. ", 12),
			}
		}
		body, err := json.Marshal(map[string]any{"model": "fixture-chat", "messages": messages})
		if err != nil {
			b.Fatal(err)
		}
		for _, candidate := range []struct{name string; call func([]byte)}{
			{"full_extract", func(body []byte) { observedPrompt = extractPromptText(body) }},
			{"protocol_probe", func(body []byte) { observedAnthropic = hasAnthropicSpecificFields(body) }},
		} {
			b.Run(fmt.Sprintf("%d_messages_%d_bytes/%s", count, len(body), candidate.name), func(b *testing.B) {
				b.ReportAllocs()
				for i := 0; i < b.N; i++ {
					candidate.call(body)
				}
			})
		}
	}
}
