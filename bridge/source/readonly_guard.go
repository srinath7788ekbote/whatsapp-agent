package main

import (
	"net/http"
	"strings"
)

// Read-only hardening (whatsapp-agent fork).
//
// The bridge's REST API can send messages, reactions, read receipts and
// typing indicators. In read-only mode none of that may leave this machine,
// so every request is checked against an allowlist BEFORE it reaches the
// mux. Deny by default: a write route added upstream later stays blocked
// until someone adds it here on purpose.
//
// Allowed:
//
//	/api/health               readiness probe
//	/api/connection           connection state and pairing QR
//	/api/connection/reconnect retry the saved session or request a new QR
//	/api/history              ask your own phone for older history of one chat
//	                          (a peer message to your primary device, never to a contact)
//
// Blocked (among anything else): /api/send, /api/react, /api/mark-read,
// /api/typing, /api/download.
//
// Off by default: POST /api/delete-chat, open only while the bridge runs with
// WHATSAPP_ALLOW_DELETE=true (delete_chat.go).
var readOnlyAllowedRoutes = map[string]struct{}{
	"/api/health":               {},
	"/api/connection":           {},
	"/api/connection/reconnect": {},
	"/api/history":              {},
}

// readOnlyRouteAllowed reports whether a request may reach the bridge's mux.
// It rejects any path that arrived with non-canonical escaping (RawPath set),
// so an encoded variant cannot be routed differently from what is checked here.
func readOnlyRouteAllowed(r *http.Request) bool {
	if r.URL == nil || r.URL.RawPath != "" {
		return false
	}
	p := r.URL.Path
	if strings.Contains(p, "//") || strings.Contains(p, "/./") || strings.Contains(p, "/../") {
		return false
	}
	if p == deleteChatRoute { // the one write route, only when the owner turned it on
		return deleteChatEnabled() && r.Method == http.MethodPost
	}
	_, ok := readOnlyAllowedRoutes[p]
	return ok
}

// readOnlyGuard wraps the REST handler so only allowlisted routes are served.
func readOnlyGuard(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if !readOnlyRouteAllowed(r) {
			w.Header().Set("Content-Type", "application/json")
			w.WriteHeader(http.StatusForbidden)
			_, _ = w.Write([]byte(`{"success":false,"message":"read-only bridge: route disabled"}`))
			return
		}
		next.ServeHTTP(w, r)
	})
}
