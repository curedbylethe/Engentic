package workflow

import (
	"bytes"
	"fmt"
	"html"
	"net/url"
	"path/filepath"
	"regexp"
	"strings"

	"github.com/yuin/goldmark"
	"github.com/yuin/goldmark/ast"
	"github.com/yuin/goldmark/extension"
	tableast "github.com/yuin/goldmark/extension/ast"
	"github.com/yuin/goldmark/renderer"
	"github.com/yuin/goldmark/text"
	"github.com/yuin/goldmark/util"
)

type recordNodes struct {
	source string
	links  map[string]string
}

func (r recordNodes) RegisterFuncs(reg renderer.NodeRendererFuncRegisterer) {
	reg.Register(ast.KindHTMLBlock, func(w util.BufWriter, source []byte, n ast.Node, entering bool) (ast.WalkStatus, error) {
		if entering {
			w.WriteString("<pre>")
			block := n.(*ast.HTMLBlock)
			for i := 0; i < block.Lines().Len(); i++ {
				seg := block.Lines().At(i)
				w.WriteString(html.EscapeString(string(seg.Value(source))))
			}
			if block.HasClosure() {
				w.WriteString(html.EscapeString(string(block.ClosureLine.Value(source))))
			}
			w.WriteString("</pre>\n")
		}
		return ast.WalkContinue, nil
	})
	reg.Register(ast.KindRawHTML, func(w util.BufWriter, source []byte, n ast.Node, entering bool) (ast.WalkStatus, error) {
		if entering {
			w.WriteString(html.EscapeString(string(n.(*ast.RawHTML).Segments.Value(source))))
		}
		return ast.WalkContinue, nil
	})
	reg.Register(ast.KindLink, func(w util.BufWriter, _ []byte, n ast.Node, entering bool) (ast.WalkStatus, error) {
		target := string(n.(*ast.Link).Destination)
		if !r.link(w, target, entering) && entering {
			if parsed, err := url.Parse(target); err == nil && parsed.Scheme == "" &&
				(strings.Contains("/"+parsed.Path, "/RESEARCH/") || strings.Contains(target, "[file left out]")) {
				w.WriteString("[file left out]")
				return ast.WalkSkipChildren, nil
			}
		}
		return ast.WalkContinue, nil
	})
	reg.Register(ast.KindImage, func(w util.BufWriter, _ []byte, n ast.Node, entering bool) (ast.WalkStatus, error) {
		r.link(w, string(n.(*ast.Image).Destination), entering)
		return ast.WalkContinue, nil
	})
	reg.Register(ast.KindAutoLink, func(w util.BufWriter, source []byte, n ast.Node, entering bool) (ast.WalkStatus, error) {
		if entering {
			link := n.(*ast.AutoLink)
			target := string(link.URL(source))
			r.link(w, target, true)
			w.WriteString(html.EscapeString(string(link.Label(source))))
			r.link(w, target, false)
		}
		return ast.WalkContinue, nil
	})
	reg.Register(tableast.KindTable, func(w util.BufWriter, _ []byte, _ ast.Node, entering bool) (ast.WalkStatus, error) {
		if entering {
			w.WriteString(`<div class="table-scroll" tabindex="0" role="region" aria-label="Table"><table>` + "\n")
		} else {
			w.WriteString("</table></div>\n")
		}
		return ast.WalkContinue, nil
	})
}

func (r recordNodes) link(w util.BufWriter, target string, entering bool) bool {
	dest := recordLink(r.source, html.UnescapeString(target), r.links)
	if dest == "" {
		return false
	}
	if entering {
		fmt.Fprintf(w, `<a href="%s" rel="noreferrer">`, html.EscapeString(dest))
	} else {
		w.WriteString("</a>")
	}
	return true
}

var recordPlainMarkdown = goldmark.New()

func recordMarkdown(out *strings.Builder, markdown, source string, links map[string]string) {
	md := goldmark.New(
		goldmark.WithExtensions(extension.NewTable(extension.WithTableCellAlignMethod(extension.TableCellAlignAttribute))),
		goldmark.WithRendererOptions(renderer.WithNodeRenderers(util.Prioritized(recordNodes{source, links}, 100))),
	)
	render := func(markdown string, inline bool) {
		data := recordTableSource([]byte(markdown))
		doc := md.Parser().Parse(text.NewReader(data))
		minLevel := 6
		ast.Walk(doc, func(n ast.Node, entering bool) (ast.WalkStatus, error) {
			if heading, ok := n.(*ast.Heading); ok && entering {
				minLevel = min(minLevel, heading.Level)
			}
			return ast.WalkContinue, nil
		})
		ast.Walk(doc, func(n ast.Node, entering bool) (ast.WalkStatus, error) {
			if entering {
				switch node := n.(type) {
				case *ast.Heading:
					node.Level = min(6, node.Level-minLevel+3)
				case *ast.Paragraph:
					recordHeaderBreaks(node, data)
				}
			}
			return ast.WalkContinue, nil
		})
		if inline && doc.ChildCount() == 1 && doc.FirstChild().Kind() == ast.KindParagraph {
			for node := doc.FirstChild().FirstChild(); node != nil; node = node.NextSibling() {
				md.Renderer().Render(out, data, node)
			}
		} else {
			md.Renderer().Render(out, data, doc)
		}
	}
	lines := strings.Split(strings.TrimSpace(markdown), "\n")
	if start, end, after := recordHeaderBlock(lines); after != 0 {
		prefix := start
		if start > 0 && lines[start-1] == "---" {
			prefix--
		}
		render(strings.Join(lines[:prefix], "\n"), false)
		writeRecordFields(out, recordFields(lines[start:end], recordHeader), render)
		lines = lines[after:]
	}
	if strings.EqualFold(filepath.Base(source), "DECISIONS.md") {
		for i, line := range lines {
			if recordDecisionField.MatchString(line) {
				render(strings.Join(lines[:i], "\n"), false)
				// The decision loader supplies complete entries, including continuations.
				for len(lines) > i {
					end := i + 1
					for end < len(lines) && !strings.HasPrefix(lines[end], "## D-") {
						end++
					}
					writeRecordFields(out, recordFields(lines[i:end], recordDecisionField), render)
					lines = lines[end:]
					if len(lines) == 0 {
						return
					}
					render(lines[0], false)
					i = 1
				}
				return
			}
		}
	}
	render(strings.Join(lines, "\n"), false)
}

// Keep adjacent header lines readable without changing the Markdown source.
func recordHeaderBreaks(p *ast.Paragraph, source []byte) {
	lines := p.Lines()
	if lines.Len() < 2 {
		return
	}
	first := lines.At(0)
	if !recordHeader.Match(first.Value(source)) {
		return
	}
	breaks := map[int]bool{}
	for i := 1; i < lines.Len(); i++ {
		line := lines.At(i)
		if recordHeader.Match(line.Value(source)) {
			previous := lines.At(i - 1)
			breaks[previous.Stop-1] = true
		}
	}
	if len(breaks) == 0 {
		return
	}
	ast.Walk(p, func(n ast.Node, entering bool) (ast.WalkStatus, error) {
		if node, ok := n.(*ast.Text); ok && entering && node.SoftLineBreak() {
			end := node.Segment.Stop
			if newline := bytes.IndexByte(source[end:], '\n'); newline >= 0 && breaks[end+newline] {
				node.SetSoftLineBreak(false)
				node.SetHardLineBreak(true)
			}
		}
		return ast.WalkContinue, nil
	})
}

type recordField struct{ key, value string }

func recordFields(lines []string, field *regexp.Regexp) []recordField {
	var fields []recordField
	for _, line := range lines {
		if field.MatchString(line) {
			key, value, _ := strings.Cut(line, ":")
			fields = append(fields, recordField{key, strings.TrimSpace(value)})
		} else if len(fields) != 0 {
			fields[len(fields)-1].value += "\n" + line
		}
	}
	return fields
}

func writeRecordFields(out *strings.Builder, fields []recordField, render func(string, bool)) {
	out.WriteString("<dl class=\"meta\">\n")
	for _, field := range fields {
		fmt.Fprintf(out, "<dt>%s</dt><dd>", html.EscapeString(field.key))
		render(strings.TrimSpace(field.value), true)
		out.WriteString("</dd>\n")
	}
	out.WriteString("</dl>\n")
}

// Find tables in CommonMark paragraphs before the table transformer can drop
// surplus cells. Use source offsets so fenced and indented code stay verbatim.
func recordTableSource(source []byte) []byte {
	type edit struct {
		start, end int
		value      string
	}
	var edits []edit
	doc := recordPlainMarkdown.Parser().Parse(text.NewReader(source))
	ast.Walk(doc, func(n ast.Node, entering bool) (ast.WalkStatus, error) {
		if !entering || n.Kind() != ast.KindParagraph {
			return ast.WalkContinue, nil
		}
		lines := n.Lines()
		for i := 1; i < lines.Len(); i++ {
			header, rule := lines.At(i-1), lines.At(i)
			if !bytes.Contains(header.Value(source), []byte("|")) {
				continue
			}
			cells := recordCells(string(rule.Value(source)))
			valid := true
			for _, cell := range cells {
				dashes := strings.Trim(strings.TrimSpace(cell), ":")
				if dashes == "" || strings.Trim(dashes, "-") != "" {
					valid = false
					break
				}
			}
			if !valid || len(recordCells(string(header.Value(source)))) != len(cells) {
				continue
			}
			for j := i - 1; j < lines.Len(); j++ {
				if j == i {
					continue
				}
				line := lines.At(j)
				raw := string(line.Value(source))
				if !strings.Contains(raw, "|") {
					continue
				}
				row := recordCells(raw)
				for k, cell := range row {
					row[k] = recordEscapeCodePipes(cell)
				}
				if len(row) > len(cells) {
					row[len(cells)-1] = strings.Join(row[len(cells)-1:], ` \| `)
					row = row[:len(cells)]
				}
				// Keep the paragraph reader's first-line indent and newline.
				prefix := raw[:len(raw)-len(strings.TrimLeft(raw, " \t"))]
				edits = append(edits, edit{line.Start, line.Stop, prefix + "| " + strings.Join(row, " | ") + " |" + raw[len(strings.TrimRight(raw, "\r\n")):]})
			}
			break
		}
		return ast.WalkContinue, nil
	})
	if len(edits) == 0 {
		return source
	}
	var out bytes.Buffer
	offset := 0
	for _, e := range edits {
		out.Write(source[offset:e.start])
		out.WriteString(e.value)
		offset = e.end
	}
	out.Write(source[offset:])
	return out.Bytes()
}

func recordEscapeCodePipes(cell string) string {
	var out strings.Builder
	width := 0
	for i := 0; i < len(cell); {
		if cell[i] == '`' {
			run := len(cell[i:]) - len(strings.TrimLeft(cell[i:], "`"))
			if width == 0 {
				width = run
			} else if width == run {
				width = 0
			}
			out.WriteString(cell[i : i+run])
			i += run
			continue
		}
		if cell[i] == '|' && width != 0 && (i == 0 || cell[i-1] != '\\') {
			out.WriteByte('\\')
		}
		out.WriteByte(cell[i])
		i++
	}
	return out.String()
}
