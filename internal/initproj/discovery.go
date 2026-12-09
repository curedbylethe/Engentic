package initproj

import (
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
	"unicode"
	"unicode/utf8"

	"github.com/BurntSushi/toml"
	"github.com/curedbylethe/agent-kit/internal/pycompat"
	"github.com/curedbylethe/agent-kit/internal/workflow"
)

const (
	discoveryOverlay = ".agents/workflow.md"
	discoverySpace   = `[\t-\r\x1c-\x20\x{85}\p{Z}]`
	maxCICandidates  = 20
)

var (
	forgeGitea   = regexp.MustCompile(`(?i)Forge:` + discoverySpace + `*Gitea`)
	branchPrefix = regexp.MustCompile(`feat/|fix/|chore/|refactor/|docs/|test/`)
	goDirective  = regexp.MustCompile(`^` + discoverySpace + `*(?:module|go)` + discoverySpace + `+[^\t-\r\x1c-\x20\x{85}\p{Z}]`)
	goWorkUse    = regexp.MustCompile(`^` + discoverySpace + `*use(?:` + discoverySpace + `|\()`)
	makeTarget   = regexp.MustCompile(`^(test|build|lint|check)` + discoverySpace + `*:`)
	justTarget   = regexp.MustCompile(`^(test|build|lint|check)(?:` + discoverySpace + `+[^:]*)?:`)
	ciRun        = regexp.MustCompile(`^` + discoverySpace + `*(?:-` + discoverySpace + `+)?run:` + discoverySpace + `*(.+)$`)
	allowedCI    = regexp.MustCompile(`^(?:(?:npm|pnpm) (?:ci|test|run (?:test|build|lint|check|bench|benchmark))|yarn (?:test|build|lint|check|bench|benchmark)|pytest|python3? -m (?:unittest|pytest)|ruff check \.|cargo (?:test|build|clippy|bench)|go (?:test|vet|build) \./\.\.\.|(?:make|just) (?:test|build|lint|check|bench|benchmark))$`)
)

func discoveryUnknown(id, detail string) map[string]any {
	return map[string]any{"id": id, "detail": detail}
}

func discoveryWhitespace(r rune) bool {
	return unicode.IsSpace(r) || '\x1c' <= r && r <= '\x1f'
}

func discoveryTrim(text string) string { return strings.TrimFunc(text, discoveryWhitespace) }

func discoveryLines(text string) []string {
	lines, _ := pycompat.SplitLines(text)
	for i, line := range lines {
		lines[i] = strings.TrimRight(line, "\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029")
	}
	return lines
}

func discoveryWord(r rune) bool { return r == '_' || unicode.IsLetter(r) || unicode.IsNumber(r) }

func discoveryHasOverlay(root string) bool {
	parentInfo, err := os.Lstat(filepath.Join(root, ".agents"))
	if err != nil || !parentInfo.IsDir() {
		return false
	}
	info, err := os.Lstat(filepath.Join(root, discoveryOverlay))
	return err == nil && info.Mode().IsRegular()
}

func discoveryOverlayGitea(root string) bool {
	if !discoveryHasOverlay(root) {
		return false
	}
	raw, _, _ := readEvidence(root, discoveryOverlay)
	inTracker := false
	for _, line := range discoveryLines(strings.ToValidUTF8(string(raw), "\uFFFD")) {
		line = discoveryTrim(line)
		if strings.HasPrefix(line, "## ") {
			inTracker = strings.EqualFold(line, "## Tracker")
			continue
		}
		if inTracker {
			for _, match := range forgeGitea.FindAllStringIndex(line, -1) {
				before, _ := utf8.DecodeLastRuneInString(line[:match[0]])
				after, _ := utf8.DecodeRuneInString(line[match[1]:])
				if !discoveryWord(before) && !discoveryWord(after) {
					return true
				}
			}
		}
	}
	return false
}

func discoverIdentity(root string, verbose io.Writer) (repoRoot string, isGit bool, identity map[string]string, unknowns, conflicts []map[string]any) {
	repoRoot = workflow.ResolvedIdentityPath(root)
	identity = map[string]string{
		"forge": "unknown", "host": "", "owner": "", "repo": "", "canonical_id": "",
		"checkout_id": hashBytes([]byte(repoRoot)),
	}
	unknowns = []map[string]any{}
	conflicts = []map[string]any{}
	top, ok, err := workflow.GitIdentityCommand(repoRoot, "rev-parse", "--show-toplevel")
	if err != nil {
		unknowns = append(unknowns, discoveryUnknown("git-unavailable", "git executable is not available; repository identity not detected."))
		return repoRoot, false, identity, unknowns, conflicts
	}
	if !ok || top == "" {
		unknowns = append(unknowns, discoveryUnknown("not-git-repo", "Directory is not a git repository."))
		return repoRoot, false, identity, unknowns, conflicts
	}
	repoRoot = workflow.ResolvedIdentityPath(top)
	identity["checkout_id"] = hashBytes([]byte(repoRoot))
	if verbose != nil {
		fmt.Fprintln(verbose, "diag: git repository detected")
	}
	remote, ok, err := workflow.GitIdentityCommand(repoRoot, "remote", "get-url", "origin")
	if err != nil || !ok || remote == "" {
		unknowns = append(unknowns, discoveryUnknown("missing-remote", "No git origin remote detected."))
	} else if parsed, err := workflow.ParseRemoteIdentity(remote); err != nil {
		unknowns = append(unknowns, discoveryUnknown("unparseable-remote", "Origin remote URL could not be parsed into a canonical identity."))
	} else {
		for key, value := range parsed {
			identity[key] = value
		}
	}
	gitea := discoveryOverlayGitea(repoRoot)
	host := identity["host"]
	switch {
	case host == "github.com":
		identity["forge"] = "github"
		if gitea {
			conflicts = append(conflicts, map[string]any{
				"id": "forge-mismatch", "detail": "Origin host github.com conflicts with Forge: Gitea in .agents/workflow.md.",
				"evidence": []string{discoveryOverlay},
			})
		}
	case gitea:
		identity["forge"] = "gitea"
	case host != "":
		unknowns = append(unknowns, discoveryUnknown("unknown-forge", fmt.Sprintf("Unrecognized forge host '%s'; declare Forge in .agents/workflow.md.", host)))
	}
	return repoRoot, true, identity, unknowns, conflicts
}

type discoveredEcosystem struct {
	Language         string   `json:"language"`
	Root             string   `json:"root"`
	Manifests        []string `json:"manifests"`
	WorkspaceMarkers []string `json:"workspace_markers"`
}

type proposalDiscovery struct {
	ecosystems     map[[2]string]*discoveredEcosystem
	verification   []map[string]any
	branchPrefixes []map[string]any
	commitStyle    any
	unknowns       []map[string]any
	ciCount        int
}

func (d *proposalDiscovery) ecosystem(language, rel string) *discoveredEcosystem {
	root := path.Dir(rel)
	key := [2]string{language, root}
	eco := d.ecosystems[key]
	if eco == nil {
		eco = &discoveredEcosystem{Language: language, Root: root, WorkspaceMarkers: []string{}}
		d.ecosystems[key] = eco
	}
	eco.Manifests = append(eco.Manifests, rel)
	return eco
}

func (d *proposalDiscovery) addCommand(command, source string) {
	d.verification = append(d.verification, map[string]any{"command": command, "source": source, "confidence": "candidate"})
}

func (d *proposalDiscovery) addUnknown(id, detail string) {
	d.unknowns = append(d.unknowns, discoveryUnknown(id, detail))
}

func discoveryTruthy(value any) bool {
	switch v := value.(type) {
	case nil:
		return false
	case bool:
		return v
	case string:
		return v != ""
	case []any:
		return len(v) != 0
	case []map[string]any:
		return len(v) != 0
	case map[string]any:
		return len(v) != 0
	case json.Number:
		f, _ := v.Float64()
		return f != 0
	case int64:
		return v != 0
	case float64:
		return v != 0
	default:
		return true
	}
}

func (d *proposalDiscovery) packageJSON(rel, text string) {
	eco := d.ecosystem("javascript", rel)
	var value any
	decoder := json.NewDecoder(strings.NewReader(text))
	decoder.UseNumber()
	if !json.Valid([]byte(text)) || decoder.Decode(&value) != nil {
		d.addUnknown("malformed-manifest", fmt.Sprintf("Malformed JSON in %s.", rel))
		return
	}
	data, ok := value.(map[string]any)
	if !ok {
		d.addUnknown("malformed-manifest", fmt.Sprintf("Expected JSON object in %s.", rel))
		return
	}
	if discoveryTruthy(data["workspaces"]) {
		eco.WorkspaceMarkers = append(eco.WorkspaceMarkers, "workspaces")
	}
	manager, _ := data["packageManager"].(string)
	manager, _, _ = strings.Cut(strings.ToLower(discoveryTrim(manager)), "@")
	declared := manager == "npm" || manager == "pnpm" || manager == "yarn"
	if !declared {
		manager = "npm"
	}
	scripts, _ := data["scripts"].(map[string]any)
	before := len(d.verification)
	for _, key := range []string{"test", "build", "lint"} {
		value, _ := scripts[key].(string)
		if discoveryTrim(value) == "" {
			continue
		}
		command := manager + " " + key
		if key != "test" && manager != "yarn" {
			command = manager + " run " + key
		}
		d.addCommand(command, rel+":scripts."+key)
	}
	if !declared && len(d.verification) != before {
		d.addUnknown("js-package-manager", fmt.Sprintf("No supported packageManager declared in %s; confirm package manager before running scripts.", rel))
	}
}

func (d *proposalDiscovery) tomlManifest(language, rel, text string) {
	eco := d.ecosystem(language, rel)
	var data map[string]any
	if _, err := toml.Decode(text, &data); err != nil || strings.HasPrefix(text, "\uFEFF") {
		d.addUnknown("malformed-manifest", fmt.Sprintf("Malformed TOML in %s.", rel))
		return
	}
	if language == "python" {
		tool, _ := data["tool"].(map[string]any)
		pytest, _ := tool["pytest"].(map[string]any)
		if _, ok := pytest["ini_options"]; ok {
			d.addCommand("pytest", rel+":tool.pytest.ini_options")
		}
		if _, ok := tool["ruff"]; ok {
			d.addCommand("ruff check .", rel+":tool.ruff")
		}
		return
	}
	if workspace, ok := data["workspace"].(map[string]any); ok {
		eco.WorkspaceMarkers = append(eco.WorkspaceMarkers, "workspace")
		if discoveryTruthy(workspace["members"]) {
			eco.WorkspaceMarkers = append(eco.WorkspaceMarkers, "workspace.members")
		}
	}
	d.addCommand("cargo test", rel)
	if discoveryTruthy(data["bench"]) {
		d.addCommand("cargo bench", rel+":bench")
	}
}

func (d *proposalDiscovery) goManifest(rel, text string, work bool) {
	eco := d.ecosystem("go", rel)
	for _, line := range discoveryLines(text) {
		if work && goWorkUse.MatchString(line) {
			eco.WorkspaceMarkers = append(eco.WorkspaceMarkers, "use")
			return
		}
		if !work && goDirective.MatchString(line) {
			d.addCommand("go test ./...", rel)
			return
		}
	}
	if !work {
		d.addUnknown("malformed-manifest", fmt.Sprintf("Missing module or go directive in %s.", rel))
	}
}

func (d *proposalDiscovery) taskRunner(rel, text string, makefile bool) {
	pattern, runner := justTarget, "just"
	if makefile {
		pattern, runner = makeTarget, "make"
	}
	seen := map[string]bool{}
	for _, line := range discoveryLines(text) {
		m := pattern.FindStringSubmatch(line)
		if m == nil || seen[m[1]] {
			continue
		}
		seen[m[1]] = true
		d.addCommand(runner+" "+m[1], rel+":"+m[1])
	}
}

func (d *proposalDiscovery) ciFile(rel, text string) {
	omitted := false
	for _, line := range discoveryLines(text) {
		if d.ciCount >= maxCICandidates {
			break
		}
		m := ciRun.FindStringSubmatch(line)
		if m == nil {
			continue
		}
		command := discoveryTrim(m[1])
		switch command {
		case "|", ">", "|-", ">-", "|+", ">+":
			continue
		}
		if len(command) >= 2 && (command[0] == '\'' || command[0] == '"') && command[0] == command[len(command)-1] {
			command = discoveryTrim(command[1 : len(command)-1])
		}
		if command == "" || strings.Contains(command, "${{") {
			continue
		}
		command = strings.Join(strings.FieldsFunc(command, discoveryWhitespace), " ")
		if !allowedCI.MatchString(command) {
			omitted = true
			continue
		}
		d.addCommand(command, rel)
		d.ciCount++
	}
	if omitted {
		d.addUnknown("ci-unrecognized-steps", fmt.Sprintf("Unrecognized inline CI step commands omitted; inspect %s locally.", rel))
	}
}

func (d *proposalDiscovery) doc(rel, text string) {
	if rel != "CONTRIBUTING.md" && rel != "AGENTS.md" {
		return
	}
	seen := map[string]bool{}
	for _, match := range branchPrefix.FindAllStringIndex(text, -1) {
		prefix := text[match[0]:match[1]]
		before, _ := utf8.DecodeLastRuneInString(text[:match[0]])
		if !discoveryWord(before) && !seen[prefix] {
			seen[prefix] = true
			d.branchPrefixes = append(d.branchPrefixes, map[string]any{"prefix": prefix, "source": rel})
		}
	}
	if d.commitStyle == nil && strings.Contains(text, "Conventional Commits") {
		d.commitStyle = map[string]any{"value": "Conventional Commits", "source": rel, "confidence": "candidate"}
	}
}

// BuildProposal gathers bounded local evidence without changing the checkout.
func BuildProposal(root string, verbose io.Writer) (map[string]any, error) {
	repoRoot, isGit, identity, unknowns, conflicts := discoverIdentity(root, verbose)
	hasOverlay := discoveryHasOverlay(repoRoot)
	paths, scanUnknowns, _ := scanFiles(repoRoot)
	d := proposalDiscovery{
		ecosystems: map[[2]string]*discoveredEcosystem{}, verification: []map[string]any{},
		branchPrefixes: []map[string]any{}, unknowns: append(unknowns, scanUnknowns...),
	}
	if verbose != nil {
		for _, unknown := range scanUnknowns {
			if detail, _ := unknown["detail"].(string); strings.HasPrefix(detail, "Reached directory entry") {
				fmt.Fprintf(verbose, "diag: entry scan cap reached (%d)\n", maxScanEntries)
			} else {
				fmt.Fprintf(verbose, "diag: scan cap reached (%d)\n", maxManifests)
			}
		}
	}
	ciFiles, docs := []string{}, []string{}
	evidence := []map[string]any{}
	for _, rel := range paths {
		raw, ev, unknown := readEvidence(repoRoot, rel)
		if unknown != nil {
			d.unknowns = append(d.unknowns, unknown)
		}
		if ev == nil {
			continue
		}
		evidence = append(evidence, ev)
		text := strings.ToValidUTF8(string(raw), "\uFFFD")
		parent, name := path.Dir(rel), path.Base(rel)
		switch name {
		case "AGENTS.md", "CONTRIBUTING.md", "README.md":
			docs = append(docs, rel)
			d.doc(rel, text)
		case "package.json":
			d.packageJSON(rel, text)
		case "tsconfig.json":
			d.ecosystem("javascript", rel)
		case "pyproject.toml":
			d.tomlManifest("python", rel, text)
		case "Cargo.toml":
			d.tomlManifest("rust", rel, text)
		case "go.mod", "go.work":
			d.goManifest(rel, text, name == "go.work")
		case "Makefile", "justfile":
			d.taskRunner(rel, text, name == "Makefile")
		default:
			if (parent == ".github/workflows" || parent == ".gitea/workflows") && strings.HasSuffix(name, ".yml") {
				ciFiles = append(ciFiles, rel)
				d.ciFile(rel, text)
			}
		}
	}
	ecosystems := make([]*discoveredEcosystem, 0, len(d.ecosystems))
	languages, manifests := []string{}, []string{}
	monorepo := false
	for _, ecosystem := range d.ecosystems {
		slices.Sort(ecosystem.WorkspaceMarkers)
		ecosystems = append(ecosystems, ecosystem)
		languages = append(languages, ecosystem.Language)
		manifests = append(manifests, ecosystem.Manifests...)
		monorepo = monorepo || ecosystem.Root != "." || len(ecosystem.WorkspaceMarkers) > 0
	}
	slices.SortFunc(ecosystems, func(a, b *discoveredEcosystem) int {
		if a.Language != b.Language {
			return strings.Compare(a.Language, b.Language)
		}
		return strings.Compare(a.Root, b.Root)
	})
	d.addUnknown("labels", "Forge labels need network access.")
	if len(ecosystems) == 0 {
		d.addUnknown("unsupported-project", "No supported ecosystem manifests detected.")
	} else if monorepo {
		d.addUnknown("monorepo", "Monorepo or workspace layout detected; confirm root vs per-package verification scope.")
	}
	slices.Sort(languages)
	languages = slices.Compact(languages)
	if len(languages) > 1 {
		slices.Sort(manifests)
		conflicts = append(conflicts, map[string]any{
			"id": "multiple-ecosystems", "detail": "Multiple ecosystems detected (" + strings.Join(languages, ", ") + ").",
			"evidence": manifests,
		})
	}
	proposal := map[string]any{
		"schema_version": schemaVersion, "status": "no-overlay-needed", "identity": identity,
		"facts": map[string]any{"root": ".", "is_git": isGit, "has_overlay": hasOverlay,
			"ecosystems": ecosystems, "ci_files": ciFiles, "docs": docs},
		"candidates": map[string]any{"verification": d.verification, "branch_prefixes": d.branchPrefixes, "commit_style": d.commitStyle},
		"unknowns":   d.unknowns, "conflicts": conflicts, "evidence": evidence, "overlay": nil,
	}
	if overlay := discoveryRenderOverlay(identity); overlay != "" {
		proposal["status"] = "proposed"
		proposal["overlay"] = map[string]any{"text": overlay, "sha256": hashBytes([]byte(overlay))}
	}
	_, digest, err := computeDigests(proposal)
	if err != nil {
		return nil, err
	}
	proposal["proposal_digest"] = digest
	return proposal, nil
}

func discoveryRenderOverlay(identity map[string]string) string {
	owner, repo, host := identity["owner"], identity["repo"], identity["host"]
	if owner == "" || repo == "" {
		return ""
	}
	if identity["forge"] == "github" {
		return fmt.Sprintf("## Tracker\n\n- Forge: GitHub (`%s/%s`)\n", owner, repo)
	}
	if identity["forge"] == "gitea" && host != "" {
		return fmt.Sprintf("## Tracker\n\n- Forge: Gitea (`https://%s/%s/%s`)\n", host, owner, repo)
	}
	return ""
}
