package chat

import (
	"fmt"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"portfolio/internal/bills"
	"portfolio/internal/market"
	"portfolio/internal/store"
)

func testDB(t *testing.T) *store.DB {
	t.Helper()
	db, err := store.Open(filepath.Join(t.TempDir(), "chat.db"))
	if err != nil {
		t.Fatalf("open db: %v", err)
	}
	t.Cleanup(func() { db.Close() })
	return db
}

func TestFormatSourcesPrintsDate(t *testing.T) {
	results := []store.SearchResult{
		{Title: "Tariffs latest", URL: "https://example.com/a", Snippet: "fresh", Text: "body", Date: "2026-11-27T16:38:22Z"},
		{Title: "Old page", URL: "https://example.com/b", Snippet: "old", Text: "body"},
	}
	formatted := formatSources(results)
	if !strings.Contains(formatted, "Tariffs latest (2026-11-27T16:38:22Z)") {
		t.Fatalf("date missing from prompt text:\n%s", formatted)
	}
	if strings.Contains(formatted, "Old page (") {
		t.Fatalf("empty date must not print brackets:\n%s", formatted)
	}
}

func TestWebSearchKeepsProviderTextAndDate(t *testing.T) {
	db := testDB(t)
	service := &Service{db: db, market: market.NewClient()}
	if err := db.SaveWebSearch("user-1", "cached query", []store.SearchResult{{
		Title: "Cached", URL: "https://example.com/c", Snippet: "snippet",
		Text: "provider summary", Date: "2026-11-27T10:00:00Z",
	}}); err != nil {
		t.Fatalf("save: %v", err)
	}

	text, found := service.webSearch("user-1", "cached query")
	if len(found) != 1 || found[0].Text != "provider summary" {
		t.Fatalf("cached results = %+v", found)
	}
	if found[0].Date != "2026-11-27T10:00:00Z" {
		t.Fatalf("date lost in cache round trip: %+v", found[0])
	}
	if !strings.Contains(text, "(2026-11-27T10:00:00Z)") {
		t.Fatalf("date missing from formatted output:\n%s", text)
	}
}

func TestWebSearchCacheExpiresAfterSixHours(t *testing.T) {
	db := testDB(t)
	if err := db.SaveWebSearch("user-1", "stale query", []store.SearchResult{{
		Title: "Stale", URL: "https://example.com/s", Snippet: "old",
	}}); err != nil {
		t.Fatalf("save: %v", err)
	}
	old := time.Now().Add(-7 * time.Hour).Unix()
	if _, err := db.Exec(`UPDATE web_searches SET created_at = ? WHERE user_id = ?`, old, "user-1"); err != nil {
		t.Fatalf("age row: %v", err)
	}
	if cached, ok := db.CachedWebSearch("user-1", "stale query", 6*3600); ok {
		t.Fatalf("seven hour old row must not be served, got %+v", cached)
	}
}

func TestWebSearchCacheIsUserScoped(t *testing.T) {
	db := testDB(t)
	if err := db.SaveWebSearch("user-1", "Gold Price", []store.SearchResult{{Title: "One"}}); err != nil {
		t.Fatalf("save: %v", err)
	}
	if _, ok := db.CachedWebSearch("user-2", "Gold Price", 3600); ok {
		t.Fatal("cache must not be served to another user")
	}
	cached, ok := db.CachedWebSearch("user-1", "  gold price ", 3600)
	if !ok || len(cached) != 1 || cached[0].Title != "One" {
		t.Fatalf("owner cache miss or wrong payload: %+v %v", cached, ok)
	}
}

func TestUsableHistoryDropsCurrentTurn(t *testing.T) {
	history := []store.ChatMessage{
		{Role: "user", Content: "earlier question"},
		{Role: "assistant", Content: "earlier answer", Status: "done"},
		{Role: "user", Content: "current question"},
		{Role: "assistant", Content: ""},
	}
	got := usableHistory(history, "current question")
	if len(got) != 2 || got[0].Content != "earlier question" || got[1].Content != "earlier answer" {
		t.Fatalf("history = %+v", got)
	}
}

func TestUsableHistoryWithStoredTurnInProgress(t *testing.T) {
	db := testDB(t)
	if _, err := db.AddChatMessage("conv-1", "user", "same question", ""); err != nil {
		t.Fatalf("add message: %v", err)
	}
	if _, err := db.CreatePendingAssistantMessage("conv-1"); err != nil {
		t.Fatalf("pending message: %v", err)
	}
	history, err := db.CompactChatHistory("conv-1", 10)
	if err != nil {
		t.Fatalf("compact: %v", err)
	}
	if got := usableHistory(history, "same question"); len(got) != 0 {
		t.Fatalf("the turn in progress must not be replayed: %+v", got)
	}
}

func TestUsableHistoryKeepsLegacyAnswers(t *testing.T) {
	history := []store.ChatMessage{
		{Role: "user", Content: "q1"},
		{Role: "assistant", Content: "legacy answer"},
		{Role: "user", Content: "new question"},
		{Role: "assistant", Content: "partial", Status: "failed"},
	}
	got := usableHistory(history, "new question")
	if len(got) != 2 || got[1].Content != "legacy answer" {
		t.Fatalf("history = %+v", got)
	}
}

func TestStripDSMLRemovesBothMarkupForms(t *testing.T) {
	plain := "Paris is up 1%. <invoke name=\"web_search\"><parameter name=\"query\">cac 40</parameter></invoke> Done."
	if got := stripDSML(plain); strings.Contains(got, "invoke") || !strings.Contains(got, "Paris") || !strings.Contains(got, "Done.") {
		t.Fatalf("plain markup not stripped: %q", got)
	}
	marked := "Answer text.\n<\uff5cDSML\uff5c\uff5cinvoke name=\"web_search\">\n<\uff5cDSML\uff5c\uff5cparameter name=\"query\">gold</\uff5cDSML\uff5c\uff5cparameter>\n</\uff5cDSML\uff5c\uff5cinvoke>"
	if got := stripDSML(marked); strings.TrimSpace(got) != "Answer text." {
		t.Fatalf("marker markup not stripped: %q", got)
	}
	if got := stripDSML("Answer <invoke name=\"web_search\">"); strings.Contains(got, "invoke") {
		t.Fatalf("unclosed tag not stripped: %q", got)
	}
}

func TestExtractWebSearchQueriesFromBothForms(t *testing.T) {
	content := "one <invoke name=\"web_search\"><parameter name=\"query\">euro dollar</parameter></invoke>" +
		" two <\uff5cDSML\uff5c\uff5cinvoke name=\"web_search\"><\uff5cDSML\uff5c\uff5cparameter name=\"query\">gold price</\uff5cDSML\uff5c\uff5cparameter></\uff5cDSML\uff5c\uff5cinvoke>"
	queries := extractWebSearchQueries(content)
	if len(queries) != 2 || queries[0] != "euro dollar" || queries[1] != "gold price" {
		t.Fatalf("queries = %q", queries)
	}
}

func TestAnswerStreamKeepsMarkupOutOfDeltas(t *testing.T) {
	parts := []string{"Let me ", "check <", "invoke name=\"web_search\">", "<parameter name=\"query\">gold</parameter>", "</invoke>", " Done."}
	full := strings.Join(parts, "")
	stream := &answerStream{}
	var shown strings.Builder
	for _, part := range parts {
		shown.WriteString(stream.write(part))
	}
	shown.WriteString(stream.flush())
	if strings.Contains(shown.String(), "invoke") {
		t.Fatalf("markup leaked to the stream: %q", shown.String())
	}
	if shown.String() != stripDSML(full) {
		t.Fatalf("streamed %q, stored %q", shown.String(), stripDSML(full))
	}
}

func TestTrimSourcesKeepsTopResults(t *testing.T) {
	var sources []store.SearchResult
	for i := 0; i < 10; i++ {
		sources = append(sources, store.SearchResult{Title: fmt.Sprintf("r%d", i), URL: "u"})
	}
	trimmed := trimSources(sources)
	if len(trimmed) != 8 || trimmed[0].Title != "r0" || trimmed[7].Title != "r7" {
		t.Fatalf("trimmed = %+v", trimmed)
	}
}

func TestPortfolioTotalsKeepCurrenciesApart(t *testing.T) {
	holdings := []store.Holding{
		{IDHolding: "1", Ticker: "AAA", Currency: "USD", Quantity: 2, PurchasePrice: 10},
		{IDHolding: "2", Ticker: "BBB", Currency: "EUR", Quantity: 1, PurchasePrice: 50},
		{IDHolding: "3", Ticker: "CCC", Currency: "", Quantity: 1, PurchasePrice: 5},
	}
	totals, currencies := portfolioTotals(holdings, map[string]float64{"AAA": 15})
	if len(currencies) != 3 || currencies[0] != "?" || currencies[1] != "EUR" || currencies[2] != "USD" {
		t.Fatalf("currencies = %q", currencies)
	}
	if totals["USD"].cost != 20 || totals["USD"].value != 30 {
		t.Fatalf("USD total = %+v", totals["USD"])
	}
	if totals["EUR"].cost != 50 || totals["EUR"].value != 50 {
		t.Fatalf("EUR total = %+v", totals["EUR"])
	}
}

func TestPositionValueFallsBackToPurchasePrice(t *testing.T) {
	holding := store.Holding{Ticker: "AAA", Quantity: 3, PurchasePrice: 7}
	if got := positionValue(holding, nil); got != 21 {
		t.Fatalf("fallback value = %v", got)
	}
	if got := positionValue(holding, map[string]float64{"AAA": 2}); got != 6 {
		t.Fatalf("close value = %v", got)
	}
}

func TestConvertCurrencySameOrEmptyIsFree(t *testing.T) {
	service := &Service{}
	if value, ok := service.convertCurrency(10, "EUR", "EUR"); value != 10 || !ok {
		t.Fatalf("same currency = %v %v", value, ok)
	}
	if value, ok := service.convertCurrency(10, "", "EUR"); value != 10 || !ok {
		t.Fatalf("empty currency = %v %v", value, ok)
	}
}

func TestNewsLimitIsClampedAndTrimmed(t *testing.T) {
	db := testDB(t)
	for i := 0; i < 25; i++ {
		if err := db.AddNews(store.News{IDNews: fmt.Sprintf("n%d", i), Title: fmt.Sprintf("title %d", i),
			Ticker: "AAPL", PublishedAt: fmt.Sprintf("%d", 1700000000+i), Summary: strings.Repeat("s", 400)}); err != nil {
			t.Fatalf("add news: %v", err)
		}
	}
	service := &Service{db: db, market: market.NewClient()}
	text := service.news("AAPL", 10000)
	if items := strings.Count(text, "\n- ") + 1; items > 20 {
		t.Fatalf("limit not clamped, %d items", items)
	}
	if len(text) > 4000+len("\n[truncated]") {
		t.Fatalf("news output not trimmed: %d bytes", len(text))
	}
}

func TestSpendingKeepsUnparseableDates(t *testing.T) {
	db := testDB(t)
	if err := bills.InitBillDB(db.DB); err != nil {
		t.Fatalf("bill db: %v", err)
	}
	if err := bills.AddExpense(bills.Expense{Description: "bad date", Amount: 10, Category: "Food", Date: "not-a-date", UserID: "u1"}); err != nil {
		t.Fatalf("add expense: %v", err)
	}
	if err := bills.AddExpense(bills.Expense{Description: "old", Amount: 99, Category: "Food", Date: "2020-01-01", UserID: "u1"}); err != nil {
		t.Fatalf("add expense: %v", err)
	}
	service := &Service{db: db}
	text := service.spending("u1", 90)
	if !strings.Contains(text, "total 10.00") {
		t.Fatalf("unparseable date dropped or old date kept:\n%s", text)
	}
}
