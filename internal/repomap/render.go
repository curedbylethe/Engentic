package repomap

import (
	"bytes"
	_ "embed"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"unicode/utf16"
)

//go:embed report.html
var report string

const lacunaTypography = "--rad:0px;" +
	"--font-disp:'Russo One','Arial Black',system-ui,sans-serif;--font-body:'Golos Text',system-ui,sans-serif;--font-mono:'JetBrains Mono',monospace}"
const neutralCSS = ":root{--bg:#F7F7F5;--surface:#ECECE8;--fg:#161614;--muted:#575752;--border:#444440;--accent:#9E2A2B;--rad:0px;" +
	"--font-disp:system-ui,sans-serif;--font-body:system-ui,sans-serif;--font-mono:ui-monospace,Menlo,monospace}"

var hexColor = regexp.MustCompile(`^#[0-9A-Fa-f]{6}$`)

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
	if theme == "aporia" {
		colors, err := lacunaColors(repo)
		if err != nil {
			return "", "", err
		}
		if colors != "" {
			return colors, theme, nil
		}
	}
	return neutralCSS, "neutral", nil
}

func lacunaColors(repo string) (string, error) {
	root := os.Getenv("APORIA_ROOT")
	if root == "" {
		root = filepath.Join(repo, "..", "Aporia")
	}
	data, err := os.ReadFile(filepath.Join(root, "aporia", "tokens.json"))
	if os.IsNotExist(err) {
		return "", nil
	}
	if err != nil {
		return "", fmt.Errorf("read Lacuna tokens: %w", err)
	}
	var tokens struct {
		Color struct {
			Ref map[string]struct {
				Value string `json:"$value"`
			}
		}
	}
	if err := json.Unmarshal(data, &tokens); err != nil {
		return "", fmt.Errorf("decode Lacuna tokens: %w", err)
	}

	var css strings.Builder
	css.WriteString(":root{")
	for _, role := range []struct{ property, token string }{
		{"bg", "bone"}, {"surface", "bone-raised"}, {"fg", "onyx"},
		{"muted", "olive-ink"}, {"border", "charcoal-rule"}, {"accent", "red"},
	} {
		value := tokens.Color.Ref[role.token].Value
		if !hexColor.MatchString(value) {
			return "", fmt.Errorf("Lacuna token %q must be a six-digit hex color", role.token)
		}
		fmt.Fprintf(&css, "--%s:%s;", role.property, value)
	}
	css.WriteString(lacunaTypography)
	return css.String(), nil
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
