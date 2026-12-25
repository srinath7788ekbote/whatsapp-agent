package main

import (
	"strings"

	waProto "go.mau.fi/whatsmeow/binary/proto"
)

// unreadableBusinessText is stored for a business message in a format the bridge
// cannot read, so its chat does not look empty and the gap stays visible.
const unreadableBusinessText = "[business message without readable text]"

// templateText returns the visible text of a business template. The text can sit
// in three places: the hydratedTemplate field, the same type inside the format
// oneof, or an interactive message inside that oneof (ads with buttons).
func templateText(tpl *waProto.TemplateMessage) string {
	for _, h := range []*waProto.TemplateMessage_HydratedFourRowTemplate{
		tpl.GetHydratedTemplate(), tpl.GetHydratedFourRowTemplate(),
	} {
		if t := joinNonEmpty(h.GetHydratedTitleText(), h.GetHydratedContentText(), h.GetHydratedFooterText()); t != "" {
			return t
		}
	}
	return interactiveText(tpl.GetInteractiveMessageTemplate())
}

// interactiveText returns the title, body and footer of an interactive message,
// else the text of the first carousel card that has any.
func interactiveText(ia *waProto.InteractiveMessage) string {
	if t := joinNonEmpty(ia.GetHeader().GetTitle(), ia.GetBody().GetText(), ia.GetFooter().GetText()); t != "" {
		return t
	}
	for _, card := range ia.GetCarouselMessage().GetCards() {
		if t := joinNonEmpty(card.GetHeader().GetTitle(), card.GetBody().GetText()); t != "" {
			return t
		}
	}
	return ""
}

// joinNonEmpty puts each non-empty value on its own line.
func joinNonEmpty(values ...string) string {
	var parts []string
	for _, v := range values {
		if v != "" {
			parts = append(parts, v)
		}
	}
	return strings.Join(parts, "\n")
}

func firstNonEmpty(values ...string) string {
	for _, v := range values {
		if v != "" {
			return v
		}
	}
	return ""
}
