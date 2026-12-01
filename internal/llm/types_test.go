package llm

import (
	"strings"
	"testing"
	"unicode/utf8"
)

func TestTruncateKeepsValidUTF8(t *testing.T) {
	value := strings.Repeat("\u20ac", 10)
	got := Truncate(value, 7)
	if got != "\u20ac\u20ac" {
		t.Fatalf("truncate = %q", got)
	}
	if len(got) > 7 || !utf8.ValidString(got) {
		t.Fatalf("invalid cut: %q", got)
	}
}

func TestTruncateHandlesNonPositiveLimit(t *testing.T) {
	if got := Truncate("abc", 0); got != "" {
		t.Fatalf("zero limit = %q", got)
	}
	if got := Truncate("abc", -3); got != "" {
		t.Fatalf("negative limit = %q", got)
	}
}

func TestTrimContextMarksTruncation(t *testing.T) {
	if got := TrimContext(strings.Repeat("a", 10), 4); got != "aaaa\n[truncated]" {
		t.Fatalf("trim = %q", got)
	}
	if got := TrimContext("short", 10); got != "short" {
		t.Fatalf("short value = %q", got)
	}
}
