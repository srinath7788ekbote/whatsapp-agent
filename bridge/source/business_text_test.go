package main

import (
	"testing"

	waProto "go.mau.fi/whatsmeow/binary/proto"
	"google.golang.org/protobuf/proto"
)

func TestExtractTextContent_BusinessFormats(t *testing.T) {
	const text = "synthetic offer"
	interactive := &waProto.InteractiveMessage{Body: &waProto.InteractiveMessage_Body{Text: proto.String(text)}}
	hydrated := &waProto.TemplateMessage_HydratedFourRowTemplate{HydratedContentText: proto.String(text)}
	card := func(m *waProto.InteractiveMessage) *waProto.InteractiveMessage {
		return &waProto.InteractiveMessage{InteractiveMessage: &waProto.InteractiveMessage_CarouselMessage_{
			CarouselMessage: &waProto.InteractiveMessage_CarouselMessage{Cards: []*waProto.InteractiveMessage{m}},
		}}
	}
	cases := []struct {
		name string
		msg  *waProto.Message
		want string
	}{
		{"interactive", &waProto.Message{InteractiveMessage: interactive}, text},
		{"interactive_title_only", &waProto.Message{InteractiveMessage: &waProto.InteractiveMessage{
			Header: &waProto.InteractiveMessage_Header{Title: proto.String(text)}}}, text},
		{"interactive_carousel", &waProto.Message{InteractiveMessage: card(interactive)}, text},
		{"template_hydrated", &waProto.Message{TemplateMessage: &waProto.TemplateMessage{HydratedTemplate: hydrated}}, text},
		{"template_hydrated_in_format", &waProto.Message{TemplateMessage: &waProto.TemplateMessage{
			Format: &waProto.TemplateMessage_HydratedFourRowTemplate_{HydratedFourRowTemplate: hydrated}}}, text},
		{"template_interactive", &waProto.Message{TemplateMessage: &waProto.TemplateMessage{
			Format: &waProto.TemplateMessage_InteractiveMessageTemplate{InteractiveMessageTemplate: interactive}}}, text},
		{"template_unreadable", &waProto.Message{TemplateMessage: &waProto.TemplateMessage{}}, unreadableBusinessText},
		{"interactive_unreadable", &waProto.Message{InteractiveMessage: &waProto.InteractiveMessage{}}, unreadableBusinessText},
		{"protocol_message_stays_empty", &waProto.Message{ProtocolMessage: &waProto.ProtocolMessage{}}, ""},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			if got := extractTextContent(tc.msg); got != tc.want {
				t.Fatalf("got %q, want %q", got, tc.want)
			}
		})
	}
}

// The footer of an ad ("Reply STOP ...") is its clearest sign, so it must not get lost.
func TestExtractTextContent_KeepsTitleBodyAndFooter(t *testing.T) {
	const want = "Title\nBody\nReply STOP to opt out"
	title, body, footer := proto.String("Title"), proto.String("Body"), proto.String("Reply STOP to opt out")
	interactive := &waProto.InteractiveMessage{
		Header: &waProto.InteractiveMessage_Header{Title: title},
		Body:   &waProto.InteractiveMessage_Body{Text: body},
		Footer: &waProto.InteractiveMessage_Footer{Text: footer},
	}
	hydrated := &waProto.TemplateMessage_HydratedFourRowTemplate{
		Title:               &waProto.TemplateMessage_HydratedFourRowTemplate_HydratedTitleText{HydratedTitleText: "Title"},
		HydratedContentText: body,
		HydratedFooterText:  footer,
	}
	for name, msg := range map[string]*waProto.Message{
		"interactive": {InteractiveMessage: interactive},
		"template":    {TemplateMessage: &waProto.TemplateMessage{HydratedTemplate: hydrated}},
		"template_interactive": {TemplateMessage: &waProto.TemplateMessage{
			Format: &waProto.TemplateMessage_InteractiveMessageTemplate{InteractiveMessageTemplate: interactive}}},
	} {
		if got := extractTextContent(msg); got != want {
			t.Errorf("%s: got %q, want %q", name, got, want)
		}
	}
}
