package session

import (
	"bufio"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"time"
)

const schemaVersion = 2

var skillPattern = regexp.MustCompile(`/([a-z][a-z0-9-]{2,32})`)
var toolLabel = regexp.MustCompile(`^[A-Za-z][A-Za-z0-9_.:-]{0,39}$`)

type observations struct {
	total int
	ids   []string
}

func (o *observations) add(id string) {
	o.total++
	if len(o.ids) == 0 || o.ids[len(o.ids)-1] != id {
		o.ids = append(o.ids, id)
	}
}

func (o observations) fields(name string) map[string]any {
	slices.Sort(o.ids)
	return map[string]any{name: o.total, "sessions": len(o.ids), "session_ids": o.ids}
}

type toolFailure struct {
	tool string
	code json.Number
}

func (f toolFailure) exitCode() any {
	if f.code == "" {
		return nil
	}
	return f.code
}

type extraction struct {
	skills       map[string]*observations
	failures     map[toolFailure]*observations
	userExcerpts []map[string]any
	toolExcerpts []map[string]any
	maxSnippets  int
}

// Extract reads local JSONL one line at a time and returns structural data and optional redacted excerpts.
func Extract(paths []string, excerpts bool, maxSnippets int) (map[string]any, error) {
	if !excerpts {
		maxSnippets = 0
	}
	state := extraction{
		skills:       map[string]*observations{},
		failures:     map[toolFailure]*observations{},
		userExcerpts: []map[string]any{},
		toolExcerpts: []map[string]any{},
		maxSnippets:  maxSnippets,
	}
	var files []os.FileInfo
	for _, path := range paths {
		info, err := os.Stat(path)
		if err != nil || !info.Mode().IsRegular() {
			continue
		}
		if slices.ContainsFunc(files, func(prior os.FileInfo) bool { return os.SameFile(info, prior) }) {
			continue
		}
		files = append(files, info)
		id := fmt.Sprintf("session-%03d", len(files))
		if err := state.read(path, id); err != nil {
			return nil, err
		}
	}
	skills := map[string]any{}
	recurringSkills := []string{}
	for name, counts := range state.skills {
		skills[name] = counts.fields("mentions")
		if len(counts.ids) >= 2 {
			recurringSkills = append(recurringSkills, name)
		}
	}
	slices.Sort(recurringSkills)

	keys := make([]toolFailure, 0, len(state.failures))
	for failure := range state.failures {
		keys = append(keys, failure)
	}
	slices.SortFunc(keys, func(a, b toolFailure) int {
		if a.tool != b.tool {
			return strings.Compare(a.tool, b.tool)
		}
		return strings.Compare(string(a.code), string(b.code))
	})

	allErrors, recurringErrors := []map[string]any{}, []map[string]any{}
	for _, failure := range keys {
		counts := state.failures[failure]
		row := counts.fields("occurrences")
		row["tool"], row["exit_code"] = failure.tool, failure.exitCode()
		allErrors = append(allErrors, row)
		if len(counts.ids) >= 2 {
			recurringErrors = append(recurringErrors, row)
		}
	}

	digest := map[string]any{
		"schema_version":        schemaVersion,
		"generated_at":          timestamp(),
		"include_excerpts":      excerpts,
		"disclosure_warning":    "Automated redaction is best-effort defense in depth, NOT a guarantee against disclosure. Manually inspect this digest and approve its exact SHA-256 in the separate approval manifest before any hosted-model access.",
		"sessions_scanned":      len(files),
		"skill_invocations":     skills,
		"recurring_skills":      recurringSkills,
		"tool_error_counts":     allErrors,
		"recurring_tool_errors": recurringErrors,
	}
	if excerpts {
		digest["redacted_user_excerpts"] = state.userExcerpts
		digest["tool_error_excerpts"] = state.toolExcerpts
	}
	return digest, nil
}

func (state *extraction) read(path, id string) (err error) {
	file, err := os.Open(path)
	if err != nil {
		return err
	}
	defer func() { err = errors.Join(err, file.Close()) }()
	reader := bufio.NewReader(file)
	for {
		line, readErr := reader.ReadString('\n')
		event, err := decodeObject(strings.TrimFunc(line, isSpace))
		if err == nil {
			state.record(event, id)
		}
		if readErr != nil {
			if errors.Is(readErr, io.EOF) {
				return nil
			}
			return readErr
		}
	}
}

func decodeObject(data string) (map[string]any, error) {
	decoder := json.NewDecoder(strings.NewReader(data))
	decoder.UseNumber()
	var object map[string]any
	if err := decoder.Decode(&object); err != nil {
		return nil, err
	}
	if object == nil {
		return nil, errors.New("JSON root must be an object")
	}
	if err := decoder.Decode(new(any)); !errors.Is(err, io.EOF) {
		return nil, errors.New("expected one JSON object")
	}
	return object, nil
}

func (state *extraction) record(event map[string]any, id string) {
	role, hasRole := event["role"]
	if !hasRole || role == "user" {
		for _, field := range []string{"text", "content", "display"} {
			if text, ok := event[field].(string); ok {
				if text != "" {
					state.recordUser(redact(text, 240), id)
				}
				break
			}
		}
	}
	exit := event["exit_code"]
	failed := exit != nil && exit != false
	if number, ok := exit.(json.Number); ok {
		if strings.ContainsAny(string(number), ".eE") {
			value, _ := strconv.ParseFloat(string(number), 64)
			failed = value != 0
		} else {
			failed = number != "0" && number != "-0"
		}
	}
	if !failed && event["is_error"] != true {
		return
	}
	failure := toolFailure{tool: "unknown"}
	if tool, ok := event["tool"].(string); ok {
		tool = strings.TrimFunc(tool, isSpace)
		if toolLabel.MatchString(tool) {
			failure.tool = tool
		}
	}
	if code, ok := exit.(json.Number); ok && !strings.ContainsAny(string(code), ".eE") {
		if code == "-0" {
			code = "0"
		}
		failure.code = code
	}
	if state.failures[failure] == nil {
		state.failures[failure] = &observations{}
	}
	state.failures[failure].add(id)
	if len(state.toolExcerpts) < state.maxSnippets {
		message, found := event["error"]
		if !found {
			message, found = event["stderr"]
		}
		summary := ""
		if found {
			switch value := message.(type) {
			case string:
				summary = redact(value, 140)
			case nil:
				summary = "None"
			case bool:
				if value {
					summary = "True"
				} else {
					summary = "False"
				}
			case json.Number:
				summary = redact(string(value), 140)
			default:
				summary = "<REDACTED_STRUCTURED_ERROR>"
			}
		}
		state.toolExcerpts = append(state.toolExcerpts, map[string]any{
			"session_id": id, "tool": failure.tool, "exit_code": failure.exitCode(), "summary": summary,
		})
	}
}

func (state *extraction) recordUser(text, id string) {
	// Redaction already normalized every whitespace run to one ASCII space.
	for part := range strings.SplitSeq(text, " ") {
		if !strings.HasPrefix(part, "/") {
			continue
		}
		match := skillPattern.FindStringSubmatchIndex(part)
		if match == nil || match[0] != 0 {
			continue
		}
		end := match[1]
		for end-match[2] >= 3 && !wordBoundary(part, end) {
			end--
		}
		if end-match[2] < 3 {
			continue
		}
		name := part[match[2]:end]
		if state.skills[name] == nil {
			state.skills[name] = &observations{}
		}
		state.skills[name].add(id)
	}
	if text != "" && len(state.userExcerpts) < state.maxSnippets {
		state.userExcerpts = append(state.userExcerpts, map[string]any{"session_id": id, "excerpt": text})
	}
}

func timestamp() string {
	return time.Now().UTC().Format(time.RFC3339)
}
