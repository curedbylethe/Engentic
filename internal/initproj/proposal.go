package initproj

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"maps"
	"os"
	"regexp"
	"slices"
	"strings"
	"unicode/utf8"

	"github.com/curedbylethe/agent-kit/internal/pycompat"
)

const schemaVersion = 1

var digestPattern = regexp.MustCompile(`^[a-f0-9]{64}$`)

func hashBytes(raw []byte) string {
	sum := sha256.Sum256(raw)
	return hex.EncodeToString(sum[:])
}

func computeDigests(proposal map[string]any) (any, string, error) {
	body := maps.Clone(proposal)
	delete(body, "proposal_digest")
	var overlaySHA any
	if overlay, ok := body["overlay"].(map[string]any); ok {
		if text, ok := overlay["text"].(string); ok {
			overlaySHA = hashBytes([]byte(text))
			overlay = maps.Clone(overlay)
			overlay["sha256"] = overlaySHA
			body["overlay"] = overlay
		}
	}
	raw, err := json.Marshal(body)
	if err != nil {
		return nil, "", err
	}
	canonical, err := pycompat.CanonicalJSON(raw)
	if err != nil {
		return nil, "", err
	}
	return overlaySHA, hashBytes(canonical), nil
}

func decodeProposal(raw []byte) (map[string]any, error) {
	if !utf8.Valid(raw) || !json.Valid(raw) {
		return nil, errors.New("invalid UTF-8 or JSON")
	}
	var proposal map[string]any
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.UseNumber()
	if err := decoder.Decode(&proposal); err != nil {
		return nil, err
	}
	if proposal == nil {
		return nil, errors.New("proposal root must be a JSON object")
	}
	// encoding/json substitutes U+FFFD for lone surrogates. Never let a
	// malformed overlay become different bytes during preparation.
	if overlay, ok := proposal["overlay"].(map[string]any); ok {
		if decoded, ok := overlay["text"].(string); ok && strings.ContainsRune(decoded, utf8.RuneError) {
			var top, original map[string]json.RawMessage
			if err := json.Unmarshal(raw, &top); err != nil {
				return nil, err
			}
			if err := json.Unmarshal(top["overlay"], &original); err != nil {
				return nil, err
			}
			canonical, err := pycompat.CanonicalJSON(original["text"])
			if err != nil {
				return nil, err
			}
			reencoded, _ := json.Marshal(decoded)
			normalized, _ := pycompat.CanonicalJSON(reencoded)
			if !bytes.Equal(canonical, normalized) {
				overlay["text"] = "\xff"
			}
		}
	}
	return proposal, nil
}

func readProposal(path string) (map[string]any, error) {
	raw, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	return decodeProposal(raw)
}

// PrepareProposal preserves discovery evidence and binds the reviewed bytes
// to the proposal using the same digests as apply.
func PrepareProposal(path, overlayPath string) (map[string]any, []string) {
	proposal, err := readProposal(path)
	if err != nil {
		return nil, []string{"Cannot read proposal or overlay: " + err.Error()}
	}
	text, err := os.ReadFile(overlayPath)
	if err != nil {
		return nil, []string{"Cannot read proposal or overlay: " + err.Error()}
	}
	if !utf8.Valid(text) {
		return nil, []string{"Cannot read proposal or overlay: invalid UTF-8"}
	}
	if problems := validateProposal(proposal, true, true); len(problems) != 0 {
		return nil, problems
	}
	proposal["status"] = "proposed"
	overlay := map[string]any{"text": string(text)}
	proposal["overlay"] = overlay
	overlaySHA, digest, err := computeDigests(proposal)
	if err != nil {
		return nil, []string{err.Error()}
	}
	overlay["sha256"] = overlaySHA
	proposal["proposal_digest"] = digest
	return proposal, validateProposal(proposal, true, true)
}

// ValidateGeneratedProposal checks the serialized shape used by both runtimes.
func ValidateGeneratedProposal(proposal map[string]any) []string {
	raw, err := json.Marshal(proposal)
	if err != nil {
		return []string{err.Error()}
	}
	decoded, err := decodeProposal(raw)
	if err != nil {
		return []string{err.Error()}
	}
	return validateProposal(decoded, true, true)
}

type proposalValidation struct {
	problems []string
}

func (v *proposalValidation) require(valid bool, message string) {
	if !valid {
		v.problems = append(v.problems, message)
	}
}

func (v *proposalValidation) object(value any, field string) map[string]any {
	object, ok := value.(map[string]any)
	v.require(ok, field+" must be an object.")
	return object
}

func (v *proposalValidation) list(value any, field string) []any {
	items, ok := value.([]any)
	v.require(ok, field+" must be a list.")
	return items
}

func (v *proposalValidation) objects(value any, field string, check func(map[string]any, string)) {
	for index, item := range v.list(value, field) {
		location := fmt.Sprintf("%s[%d]", field, index)
		if object := v.object(item, location); object != nil {
			check(object, location)
		}
	}
}

func validList(value any, valid func(any) bool) bool {
	items, ok := value.([]any)
	return ok && !slices.ContainsFunc(items, func(item any) bool { return !valid(item) })
}

func nonempty(value any) bool {
	text, ok := value.(string)
	return ok && text != ""
}

func relative(value any, allowDot bool) bool {
	text, ok := value.(string)
	return ok && safeRelative(text, allowDot)
}

func digestValue(value any) bool {
	text, ok := value.(string)
	return ok && digestPattern.MatchString(text)
}

func integerSize(value any) bool {
	number, ok := value.(json.Number)
	text := string(number)
	return ok && !strings.ContainsAny(text, ".eE") &&
		(!strings.HasPrefix(text, "-") || text == "-0")
}

func validateProposal(p map[string]any, checkDigests, checkEvidencePaths bool) []string {
	var v proposalValidation
	version, _ := p["schema_version"].(json.Number)
	n, _ := version.Float64()
	v.require(n == schemaVersion, "schema_version must be 1.")
	status, _ := p["status"].(string)
	v.require(status == "proposed" || status == "no-overlay-needed", "Invalid status.")
	if identity := v.object(p["identity"], "identity"); identity != nil {
		forge, _ := identity["forge"].(string)
		v.require(forge == "github" || forge == "gitea" || forge == "unknown", "Invalid identity.forge.")
		for _, field := range []string{"host", "owner", "repo", "canonical_id"} {
			_, ok := identity[field].(string)
			v.require(ok, "identity."+field+" must be a string.")
		}
		checkout, _ := identity["checkout_id"].(string)
		v.require(digestPattern.MatchString(strings.TrimSuffix(checkout, "\n")), "identity.checkout_id must be a 64-char hex sha256.")
	}
	if facts := v.object(p["facts"], "facts"); facts != nil {
		v.require(facts["root"] == ".", "facts.root must be '.'.")
		for _, field := range []string{"is_git", "has_overlay"} {
			_, ok := facts[field].(bool)
			v.require(ok, "facts."+field+" must be a boolean.")
		}
		isPath := func(value any) bool { return relative(value, false) }
		v.objects(facts["ecosystems"], "facts.ecosystems", func(eco map[string]any, field string) {
			language, _ := eco["language"].(string)
			v.require(slices.Contains([]string{"javascript", "python", "rust", "go"}, language), field+".language invalid.")
			v.require(relative(eco["root"], true), field+".root must be a safe relative POSIX path.")
			v.require(validList(eco["manifests"], isPath), field+".manifests must contain safe relative paths.")
			v.require(validList(eco["workspace_markers"], func(value any) bool {
				_, ok := value.(string)
				return ok
			}), field+".workspace_markers must be a list of strings.")
		})
		for _, field := range []string{"ci_files", "docs"} {
			v.require(validList(facts[field], isPath), "facts."+field+" must be a list of safe relative POSIX paths.")
		}
	}
	if candidates := v.object(p["candidates"], "candidates"); candidates != nil {
		v.objects(candidates["verification"], "candidates.verification", func(item map[string]any, field string) {
			v.require(nonempty(item["command"]), field+".command must be non-empty.")
			v.require(nonempty(item["source"]), field+".source must be non-empty.")
			v.require(item["confidence"] == "candidate", field+".confidence must be 'candidate'.")
		})
		v.objects(candidates["branch_prefixes"], "candidates.branch_prefixes", func(item map[string]any, field string) {
			v.require(nonempty(item["prefix"]), field+".prefix must be non-empty.")
			v.require(nonempty(item["source"]), field+".source must be non-empty.")
		})
		if candidates["commit_style"] != nil {
			const field = "candidates.commit_style"
			if style := v.object(candidates["commit_style"], field); style != nil {
				v.require(nonempty(style["value"]), field+".value must be non-empty.")
				v.require(nonempty(style["source"]), field+".source must be non-empty.")
				v.require(style["confidence"] == "candidate", field+".confidence must be 'candidate'.")
			}
		}
	}
	v.objects(p["unknowns"], "unknowns", func(item map[string]any, field string) {
		v.require(nonempty(item["id"]) && nonempty(item["detail"]), field+" must have non-empty id and detail.")
	})
	v.objects(p["conflicts"], "conflicts", func(item map[string]any, field string) {
		v.require(nonempty(item["id"]), field+".id must be non-empty.")
		v.require(nonempty(item["detail"]), field+".detail must be non-empty.")
		v.require(validList(item["evidence"], func(value any) bool {
			return relative(value, false)
		}), field+".evidence must be a list of safe relative POSIX paths.")
	})
	v.objects(p["evidence"], "evidence", func(item map[string]any, field string) {
		path, _ := item["path"].(string)
		if checkEvidencePaths {
			v.require(safeRelative(path, false) && !forbiddenPath(path), field+".path must be a safe non-secret relative POSIX path.")
		} else {
			v.require(path != "", field+".path must be a non-empty string.")
		}
		v.require(integerSize(item["bytes"]), field+".bytes must be a non-negative integer.")
		v.require(digestValue(item["sha256"]), field+".sha256 must be a 64-character lowercase hex digest.")
	})
	switch status {
	case "proposed":
		if overlay := v.object(p["overlay"], "overlay"); overlay != nil {
			text, _ := overlay["text"].(string)
			switch {
			case text == "":
				v.require(false, "overlay.text must be a non-empty string.")
			case !utf8.ValidString(text):
				v.require(false, "overlay.text must be valid UTF-8.")
			case strings.Contains(text, "\r") || !strings.HasSuffix(text, "\n") || strings.HasSuffix(text, "\n\n"):
				v.require(false, "overlay.text must use LF newlines and end with a single trailing newline.")
			}
			v.require(digestValue(overlay["sha256"]), "overlay.sha256 must be a 64-character lowercase hex digest.")
			if checkDigests && len(v.problems) == 0 {
				v.require(overlay["sha256"] == hashBytes([]byte(text)), "overlay.sha256 does not match overlay.text.")
			}
		}
	case "no-overlay-needed":
		v.require(p["overlay"] == nil, "overlay must be null when status is 'no-overlay-needed'.")
	}
	v.require(digestValue(p["proposal_digest"]), "proposal_digest must be a 64-character lowercase hex digest.")
	if checkDigests && len(v.problems) == 0 {
		_, expected, err := computeDigests(p)
		v.require(err == nil && p["proposal_digest"] == expected, "proposal_digest does not match canonical proposal contents.")
	}
	return v.problems
}
