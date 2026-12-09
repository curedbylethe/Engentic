package initproj

import (
	"crypto/rand"
	"errors"
	"io"
	"io/fs"
	"maps"
	"os"
)

const agentsDirectory = ".agents"
const workflowFile = "workflow.md"

// ApplyProposal revalidates a reviewed proposal and publishes its overlay if absent.
func ApplyProposal(proposalPath, root string) (result map[string]any, created bool) {
	result = map[string]any{
		"mode": "apply", "status": "refused", "reason": nil,
		"path": agentsDirectory + "/" + workflowFile, "overlay_sha256": nil,
	}
	refuse := func(reason string) (map[string]any, bool) {
		result["reason"] = reason
		return result, false
	}

	proposal, err := readProposal(proposalPath)
	if err != nil {
		return refuse("parse-error")
	}
	overlay, _ := proposal["overlay"].(map[string]any)
	if stored, ok := overlay["sha256"].(string); ok {
		result["overlay_sha256"] = stored
	}
	if len(validateProposal(proposal, false, false)) != 0 {
		return refuse("schema-mismatch")
	}
	overlaySHA, digest, err := computeDigests(proposal)
	if err != nil || (overlay != nil && overlay["sha256"] != overlaySHA) || proposal["proposal_digest"] != digest {
		return refuse("digest-mismatch")
	}

	repoRoot, _, identity, _, _ := discoverIdentity(root, io.Discard)
	if !freshEvidence(repoRoot, proposal["evidence"].([]any)) {
		return refuse("evidence-stale")
	}
	reviewedIdentity := proposal["identity"].(map[string]any)
	for _, field := range []string{"host", "owner", "repo", "canonical_id", "checkout_id"} {
		if reviewedIdentity[field] != identity[field] {
			return refuse("identity-mismatch")
		}
	}

	repo, err := os.OpenRoot(repoRoot)
	if err != nil {
		return refuse("unsafe-path")
	}
	defer repo.Close()

	info, err := repo.Lstat(agentsDirectory)
	var agents *os.Root
	switch {
	case err == nil:
		agents = openAgents(repo, info)
		if agents == nil {
			return refuse("unsafe-path")
		}
		defer agents.Close()
		if reason := overlayConflict(agents); reason != "" {
			return refuse(reason)
		}
	case !errors.Is(err, fs.ErrNotExist):
		return refuse("unsafe-path")
	}
	if proposal["status"] == "no-overlay-needed" || overlay == nil {
		result["overlay_sha256"] = nil
		return refuse("no-overlay")
	}

	if agents == nil {
		err := repo.Mkdir(agentsDirectory, 0o755)
		createdDirectory := err == nil
		if err != nil && !errors.Is(err, fs.ErrExist) {
			return refuse("unsafe-path")
		}
		info, err := repo.Lstat(agentsDirectory)
		if err != nil {
			return refuse("unsafe-path")
		}
		agents = openAgents(repo, info)
		if agents == nil {
			return refuse("unsafe-path")
		}
		defer agents.Close()
		if createdDirectory {
			dir, err := agents.Open(".")
			if err != nil {
				return refuse("unsafe-path")
			}
			err = dir.Chmod(0o755)
			dir.Close()
			if err != nil {
				return refuse("unsafe-path")
			}
		} else if reason := overlayConflict(agents); reason != "" {
			return refuse(reason)
		}
	}

	if reason := publishOverlay(repo, agents, []byte(overlay["text"].(string)), agents.Link); reason != "" {
		return refuse(reason)
	}
	result["status"] = "created"
	return result, true
}

func freshEvidence(root string, evidence []any) bool {
	recorded := make(map[string]string, len(evidence))
	for _, item := range evidence {
		entry := item.(map[string]any)
		path := entry["path"].(string)
		_, found, _ := readEvidence(root, path)
		expected := entry["sha256"].(string)
		if found == nil || found["sha256"] != expected {
			return false
		}
		recorded[path] = expected
	}

	paths, _, incomplete := scanFiles(root)
	if incomplete {
		return false
	}
	current := make(map[string]string, len(paths))
	for _, path := range paths {
		_, entry, _ := readEvidence(root, path)
		if entry != nil {
			current[path] = entry["sha256"].(string)
		}
	}
	return maps.Equal(recorded, current)
}

// OpenRoot can follow internal symlinks. Require the directory inode seen by Lstat.
func openAgents(repo *os.Root, expected fs.FileInfo) *os.Root {
	if !expected.IsDir() {
		return nil
	}
	agents, err := repo.OpenRoot(agentsDirectory)
	if err != nil {
		return nil
	}
	info, err := agents.Stat(".")
	if err != nil || !os.SameFile(info, expected) || !matchesAgents(repo, info) {
		agents.Close()
		return nil
	}
	return agents
}

func matchesAgents(repo *os.Root, expected fs.FileInfo) bool {
	info, err := repo.Lstat(agentsDirectory)
	return err == nil && info.IsDir() && os.SameFile(info, expected)
}

func overlayConflict(agents *os.Root) string {
	_, err := agents.Lstat(workflowFile)
	switch {
	case err == nil:
		return "overlay-exists"
	case !errors.Is(err, fs.ErrNotExist):
		return "unsafe-path"
	default:
		return ""
	}
}

func publishOverlay(repo, agents *os.Root, contents []byte, link func(string, string) error) string {
	info, err := agents.Stat(".")
	if err != nil {
		return "unsafe-path"
	}
	name := ".workflow.md.tmp." + rand.Text()
	file, err := agents.OpenFile(name, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0o644)
	if err != nil {
		return "unsafe-path"
	}
	defer agents.Remove(name)
	tempInfo, err := file.Stat()
	if err == nil {
		err = file.Chmod(0o644)
	}
	if err == nil {
		_, err = file.Write(contents)
	}
	if err == nil {
		err = file.Sync()
	}
	closeErr := file.Close()
	if err != nil || closeErr != nil || !matchesAgents(repo, info) {
		return "unsafe-path"
	}

	if err := link(name, workflowFile); err != nil {
		if errors.Is(err, fs.ErrExist) {
			return "destination-created"
		}
		return "unsafe-path"
	}
	if !matchesAgents(repo, info) {
		if linked, err := agents.Lstat(workflowFile); err == nil && os.SameFile(linked, tempInfo) {
			agents.Remove(workflowFile)
		}
		return "unsafe-path"
	}
	return ""
}
