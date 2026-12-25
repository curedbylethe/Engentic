package install

import (
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
)

const (
	legacySafetyHookGuide   = "https://github.com/curedbylethe/Engentic/blob/main/docs/SECURITY-MODEL.md#migrating-from-the-legacy-safety-hook"
	legacySafetyHookCommand = "engentic hook remove --apply"
	legacySafetyHookAction  = "The legacy regex hook is deprecated because it cannot enforce execution policy. Configure native harness permissions and sandboxing before removing it."
)

// LegacySafetyHookRetirement is the nonblocking notice for legacy CLI callers.
const LegacySafetyHookRetirement = "Engentic's legacy safety hook has been retired and no longer checks tool calls. Configure native harness permissions and sandboxing, then run engentic doctor for removal instructions. " + legacySafetyHookGuide

func inspectLegacySafetyHooks(home string, harnesses []string, assets fs.FS) []DoctorCheck {
	var verified []hookConfigFile
	var manual []DoctorCheck
	scopeByHarness := len(harnesses) != len(DefaultHarnesses)
	for _, harness := range harnesses {
		target, ok := safetyHookTargetPath(home, harness)
		if !ok {
			continue
		}
		// Isolate inspection failures so a problem in one harness cannot hide
		// a verified hook in another.
		plan, err := planSafetyHookRemovalMode(home, []string{harness}, assets, true)
		if err != nil {
			scopeByHarness = true
			manual = append(manual, legacySafetyHookFinding(harness, target, err.Error(), "Review the configuration manually.", "", true))
			continue
		}
		for _, entry := range plan.Entries {
			verified = append(verified, hookConfigFile{harness: entry.Harness, path: entry.Target})
		}
		for _, skip := range plan.Skipped {
			if skip.Manual == safetyHookManualMalform && !skip.legacyReference {
				continue
			}
			pathRefused := skip.Manual == safetyHookManualPath
			scopeByHarness = scopeByHarness || pathRefused
			unverified := pathRefused || skip.Manual == safetyHookManualMalform
			manual = append(manual, legacySafetyHookFinding(skip.Harness, skip.Target, skip.Reason, skip.Manual, "", unverified))
		}
	}
	if len(verified) == 0 {
		return manual
	}
	commandWithHome := legacySafetyHookCommand
	targetHome, err := filepath.Abs(home)
	if err != nil {
		targetHome = home
	}
	if defaultHome, err := os.UserHomeDir(); err != nil || !samePath(filepath.Clean(defaultHome), targetHome) {
		commandWithHome += flagArg("home", targetHome)
	}
	checks := make([]DoctorCheck, 0, len(verified)+len(manual))
	for _, entry := range verified {
		command := commandWithHome
		if scopeByHarness {
			command += flagArg("only", entry.harness)
		}
		checks = append(checks, legacySafetyHookFinding(entry.harness, entry.path, "", "", command, false))
	}
	return append(checks, manual...)
}

func legacySafetyHookFinding(harness, location, reason, manual, command string, unverified bool) DoctorCheck {
	check := DoctorCheck{
		Severity: "WARN",
		Check:    "legacy-safety-hook",
		Harness:  harness,
		Location: location,
		Action:   legacySafetyHookAction,
		Command:  command,
		Guide:    legacySafetyHookGuide,
	}
	title := "Legacy Engentic safety hook"
	fields := []doctorField{{"Location", check.Location}, {"Guide", check.Guide}}
	if unverified {
		check.Check = "legacy-safety-hook-inspection"
		title = "Legacy safety hook inspection incomplete"
	} else if manual != "" {
		title = "Possible modified legacy Engentic safety hook"
	}
	if manual != "" {
		check.Action += " " + manual
	}
	check.Detail = fmt.Sprintf("%s at %s (%s). %s", title, location, harness, check.Action)
	if reason != "" {
		check.Detail += " " + reason
	}
	if check.Command != "" {
		check.Detail += " Run " + check.Command + "."
	}
	check.Detail += " Guide: " + check.Guide
	check.text = doctorPresentation{
		title: title, harness: check.Harness, fields: fields, action: check.Action, command: check.Command,
	}
	return check
}
