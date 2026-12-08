package workflow

import (
	"errors"
	"os"
	"regexp"
	"strings"

	"github.com/curedbylethe/agent-kit/internal/fsx"
)

var (
	legacyPlanNumber     = regexp.MustCompile(`^PR-([1-9][0-9]*)$`)
	legacyFastlaneNumber = regexp.MustCompile(`^PR-([1-9][0-9]*)\.md$`)
	researchRevision     = regexp.MustCompile(`^[0-9a-fA-F]{7,64}$`)
)

type migrationCandidate struct {
	source, target, number string
	flat, research         bool
	action                 string
}

func migrationCandidates(root, namespace string, forge *forgeIdentity) []migrationCandidate {
	oldRoot := forge.legacyRoot(root)
	fastlane := joinPlanPath(namespace, "FASTLANE")
	research := joinPlanPath(namespace, "RESEARCH")
	var candidates []migrationCandidate
	for _, entry := range identityEntries(oldRoot, true) {
		name := entry.Name()
		source := joinPlanPath(oldRoot, name)
		if match := legacyPlanNumber.FindStringSubmatch(name); match != nil && identityDir(source) {
			candidates = append(candidates, migrationCandidate{
				source: source, target: joinPlanPath(namespace, "issue-"+match[1]), number: match[1],
			})
		}
	}
	oldFastlane := joinPlanPath(oldRoot, "FASTLANE")
	for _, entry := range identityEntries(oldFastlane, true) {
		name := entry.Name()
		stem, md := strings.CutSuffix(name, ".md")
		if !md {
			continue
		}
		source := joinPlanPath(oldFastlane, name)
		if match := legacyFastlaneNumber.FindStringSubmatch(name); match != nil {
			candidates = append(candidates, migrationCandidate{
				source: source, target: joinPlanPath(fastlane, "issue-"+match[1]+".md"), number: match[1],
			})
		} else if planSlug.MatchString(stem) {
			candidates = append(candidates, migrationCandidate{source: source, target: joinPlanPath(fastlane, name)})
		}
	}
	oldResearch := joinPlanPath(oldRoot, "RESEARCH")
	for _, entry := range identityEntries(oldResearch, true) {
		name := entry.Name()
		if strings.HasSuffix(name, ".md") {
			candidates = append(candidates, migrationCandidate{
				source: joinPlanPath(oldResearch, name), target: joinPlanPath(research, name), research: true,
			})
		}
	}
	flatPlan := regexp.MustCompile(`^PR-` + regexp.QuoteMeta(forge.repo()) + `-([1-9][0-9]*)$`)
	for _, entry := range identityEntries(root, true) {
		name := entry.Name()
		source := joinPlanPath(root, name)
		if match := flatPlan.FindStringSubmatch(name); match != nil && identityDir(source) {
			candidates = append(candidates, migrationCandidate{
				source: source, target: joinPlanPath(namespace, "issue-"+match[1]), number: match[1], flat: true,
			})
		}
	}
	flatFastlane := regexp.MustCompile(`^` + regexp.QuoteMeta(forge.repo()) + `-([1-9][0-9]*)\.md$`)
	flatRoot := joinPlanPath(root, "FASTLANE")
	for _, entry := range identityEntries(flatRoot, true) {
		name := entry.Name()
		if match := flatFastlane.FindStringSubmatch(name); match != nil {
			candidates = append(candidates, migrationCandidate{
				source: joinPlanPath(flatRoot, name), target: joinPlanPath(fastlane, "issue-"+match[1]+".md"),
				number: match[1], flat: true,
			})
		}
	}
	return candidates
}

func migrationMetadata(path string) string {
	if identityDir(path) {
		return joinPlanPath(path, "README.md")
	}
	return path
}

func migrationSymlink(path string) bool {
	info, err := os.Lstat(path)
	return err == nil && info.Mode()&os.ModeSymlink != 0
}

func migrationSymlinkBetween(path, root string) bool {
	for {
		if migrationSymlink(path) {
			return true
		}
		if path == root {
			return false
		}
		parent := planParent(path)
		if parent == path {
			return true
		}
		path = parent
	}
}

func checkMigration(candidate migrationCandidate, root string, forge *forgeIdentity, id gitIdentity) (string, error) {
	meta := migrationMetadata(candidate.source)
	if migrationSymlink(meta) || migrationSymlinkBetween(candidate.source, root) || migrationSymlinkBetween(candidate.target, root) {
		return "symlink-refused", nil
	}
	headers, err := readPlanHeaders(meta)
	if err != nil {
		return "", err
	}
	repo := parseOptionalRemote(headers["repo"])
	matches := repo != nil && repo.canonical() == forge.canonical()
	switch {
	case candidate.flat && !matches:
		return "", nil
	case headers["repo"] == "" && candidate.research && headers["target"] != "":
		target := headers["target"]
		at := strings.LastIndexByte(target, '@')
		if at < 0 || !researchRevision.MatchString(target[at+1:]) ||
			lowerIdentityText(target[:at]) != strings.Join(forge.parts, "/") {
			return "repo-mismatch", nil
		}
	case headers["repo"] == "":
		return "missing-repo-header", nil
	case !matches:
		return "repo-mismatch", nil
	}
	if recorded := headers["repo-id"]; recorded != "" && recorded != id.id {
		return "identity-mismatch", nil
	}
	if candidate.number != "" && !legacyIssueMatches(issueInHeaders(headers), candidate.number, forge, "") {
		return "issue-mismatch", nil
	}
	return "move", nil
}

func applyMigration(candidate migrationCandidate, id gitIdentity) error {
	if err := os.MkdirAll(planParent(candidate.target), 0777); err != nil {
		return err
	}
	if err := fsx.RenameNoReplace(candidate.source, candidate.target); err != nil {
		return err
	}
	meta := migrationMetadata(candidate.target)
	headers, err := readPlanHeaders(meta)
	if err != nil || headers["repo-id"] != "" {
		return err
	}
	data, err := os.ReadFile(meta)
	if err != nil {
		return err
	}
	info, err := os.Stat(meta)
	if err != nil {
		return err
	}
	return fsx.AtomicWrite(meta, append([]byte("Repo-ID: "+id.id+"\n"), data...), info.Mode().Perm())
}

// MigratePlans previews legacy plan moves and applies them when requested.
func MigratePlans(planRoot, repoRoot string, remote *string, apply bool) ([]map[string]any, error) {
	results := []map[string]any{}
	remote = remoteForCheckout(repoRoot, remote)
	if remote == nil {
		return results, nil
	}
	forge, err := parseForgeRemote(*remote)
	if err != nil {
		return nil, err
	}
	id, err := readGitIdentity(repoRoot)
	if err != nil {
		return nil, err
	}
	root := joinPlanPath(planRoot)
	namespace, err := planNamespace(root, id, false)
	if err != nil {
		return nil, err
	}
	candidates := migrationCandidates(root, namespace, forge)
	targetCounts := make(map[string]int)
	for i, candidate := range candidates {
		action, err := checkMigration(candidate, root, forge, id)
		if err != nil {
			return nil, err
		}
		candidates[i].action = action
		if action == "move" {
			targetCounts[candidate.target]++
		}
	}
	for _, candidate := range candidates {
		action := candidate.action
		if action == "" {
			continue
		}
		if action == "move" {
			_, existsErr := os.Lstat(candidate.target)
			switch {
			case targetCounts[candidate.target] > 1:
				action = "target-collision"
			case existsErr == nil:
				action = "target-exists"
			case apply:
				action = "moved"
				if err := applyMigration(candidate, id); err != nil {
					action = "failed: " + migrationError(err)
				}
			}
		}
		results = append(results, map[string]any{"from": candidate.source, "to": candidate.target, "action": action})
	}
	return results, nil
}

func migrationError(err error) string {
	var pathErr *os.PathError
	var linkErr *os.LinkError
	switch {
	case errors.As(err, &pathErr):
		return pathErr.Err.Error()
	case errors.As(err, &linkErr):
		return linkErr.Err.Error()
	default:
		return err.Error()
	}
}
