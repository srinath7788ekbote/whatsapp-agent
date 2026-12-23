package main

import (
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
		if t := firstNonEmpty(h.GetHydratedContentText(), h.GetHydratedTitleText(), h.GetHydratedFooterText()); t != "" {
			return t
		}
	}
	return interactiveText(tpl.GetInteractiveMessageTemplate())
}

// interactiveText returns the body of an interactive message, else its title or
// footer, else the text of the first carousel card that has any.
func interactiveText(ia *waProto.InteractiveMessage) string {
	if t := firstNonEmpty(ia.GetBody().GetText(), ia.GetHeader().GetTitle(), ia.GetFooter().GetText()); t != "" {
		return t
	}
	for _, card := range ia.GetCarouselMessage().GetCards() {
		if t := firstNonEmpty(card.GetBody().GetText(), card.GetHeader().GetTitle()); t != "" {
			return t
		}
	}
	return ""
}

func firstNonEmpty(values ...string) string {
	for _, v := range values {
		if v != "" {
			return v
		}
	}
	return ""
}
