package repomap

import (
	"bytes"
	_ "embed"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"unicode/utf16"
)

//go:embed report.html
var report string

const aporiaCSS = ":root{--bg:#EDE4D3;--surface:#E0D8C8;--fg:#0D0D0D;--muted:#524F48;--border:#3A3A36;--accent:#B01E28;--rad:0px;" +
	"--font-disp:'Russo One','Arial Black',system-ui,sans-serif;--font-body:'Golos Text',system-ui,sans-serif;--font-mono:'JetBrains Mono',monospace}"
const neutralCSS = ":root{--bg:#F7F7F5;--surface:#ECECE8;--fg:#161614;--muted:#575752;--border:#444440;--accent:#9E2A2B;--rad:0px;" +
	"--font-disp:system-ui,sans-serif;--font-body:system-ui,sans-serif;--font-mono:ui-monospace,Menlo,monospace}"

var escapeTitle = strings.NewReplacer("&", "&amp;", "<", "&lt;", ">", "&gt;", `"`, "&quot;", "'", "&#x27;")
var escapeScript = strings.NewReplacer("</", `<\/`, "<!--", `<\!--`)

// Theme selects the existing repository palette.
func Theme(repo, theme string) (colors, selected string, err error) {
	if theme == "auto" {
		theme = "neutral"
		overlay := filepath.Join(repo, ".agents", "workflow.md")
		info, err := os.Stat(overlay)
		switch {
		case err == nil && info.Mode().IsRegular():
			data, err := os.ReadFile(overlay)
			if err != nil {
				return "", "", err
			}
			if strings.Contains(strings.ToLower(string(data)), "design: aporia") {
				theme = "aporia"
			}
		case err != nil && !os.IsNotExist(err):
			return "", "", err
		}
	}
	colors = neutralCSS
	if theme == "aporia" {
		colors = aporiaCSS
	}
	return colors, theme, nil
}

// Render preserves the offline layout and theme selection of the original exporter.
func Render(graph Graph, repo, theme string) (html, selectedTheme string, err error) {
	colors, theme, err := Theme(repo, theme)
	if err != nil {
		return "", "", err
	}
	var raw bytes.Buffer
	encoder := json.NewEncoder(&raw)
	encoder.SetEscapeHTML(false)
	if err := encoder.Encode(graph); err != nil {
		return "", "", err
	}
	payload := escapeScript.Replace(pythonJSON(strings.TrimSuffix(raw.String(), "\n")))
	title := escapeTitle.Replace(fmt.Sprintf("%s Architecture Map (%s)", graph.Repo, graph.Head))
	return strings.NewReplacer(
		"@@TITLE@@", title, "@@COLORS@@", colors, "@@THEME@@", theme, "@@PAYLOAD@@", payload,
	).Replace(report), theme, nil
}

// pythonJSON keeps the original exporter's spaced separators and ASCII escapes.
func pythonJSON(compact string) string {
	var out strings.Builder
	inString, escaped := false, false
	for _, r := range compact {
		switch {
		case escaped:
			escaped = false
		case r == '\\':
			escaped = true
		case r == '"':
			inString = !inString
		case r >= 0x10000:
			high, low := utf16.EncodeRune(r)
			fmt.Fprintf(&out, `\u%04x\u%04x`, high, low)
			continue
		case r >= 0x7f:
			fmt.Fprintf(&out, `\u%04x`, r)
			continue
		case !inString && (r == ':' || r == ','):
			out.WriteRune(r)
			out.WriteByte(' ')
			continue
		}
		out.WriteRune(r)
	}
	return out.String()
}
