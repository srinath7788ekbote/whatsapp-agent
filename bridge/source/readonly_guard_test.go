package main

import (
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestReadOnlyGuardBlocksWriteRoutes(t *testing.T) {
	reached := false
	inner := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		reached = true
		w.WriteHeader(http.StatusOK)
	})
	guard := readOnlyGuard(inner)

	blocked := []string{
		"/api/send",
		"/api/react",
		"/api/mark-read",
		"/api/typing",
		"/api/download",
		"/api/send/",
		"/api//send",
		"/api/./send",
		"/api/health/../send",
		"/api/%73end",
		"/api%2Fsend",
		"/API/SEND",
		"/",
		"/api/new-upstream-write-route",
	}
	for _, target := range blocked {
		reached = false
		rec := httptest.NewRecorder()
		guard.ServeHTTP(rec, httptest.NewRequest(http.MethodPost, target, nil))
		if rec.Code != http.StatusForbidden || reached {
			t.Errorf("%s: got status %d, reached inner=%v; want 403 and not reached", target, rec.Code, reached)
		}
	}
}

func TestReadOnlyGuardAllowsReadRoutes(t *testing.T) {
	for _, target := range []string{"/api/health", "/api/connection", "/api/connection/reconnect", "/api/history"} {
		reached := false
		inner := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			reached = true
			w.WriteHeader(http.StatusOK)
		})
		rec := httptest.NewRecorder()
		readOnlyGuard(inner).ServeHTTP(rec, httptest.NewRequest(http.MethodGet, target, nil))
		if rec.Code != http.StatusOK || !reached {
			t.Errorf("%s: got status %d, reached inner=%v; want 200 and reached", target, rec.Code, reached)
		}
	}
}

func TestReadOnlyDefaultsOff(t *testing.T) {
	t.Setenv("WEBHOOK_ENABLED", "")
	t.Setenv("WHATSAPP_AUTO_DOWNLOAD_MEDIA", "")
	if webhooksEnabled() {
		t.Error("webhooks must default to off in the read-only fork")
	}
	if autoDownloadMediaEnabled() {
		t.Error("media auto-download must default to off in the read-only fork")
	}
}
