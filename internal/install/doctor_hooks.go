package install

import (
	"fmt"
	"io/fs"
)

const (
	legacySafetyHookGuide   = "https://github.com/curedbylethe/Engentic/blob/main/docs/SECURITY-MODEL.md#migrating-from-the-legacy-safety-hook"
	legacySafetyHookCommand = "engentic hook remove --apply"
	legacySafetyHookAction  = "The legacy regex hook is deprecated because it cannot enforce execution policy. Configure native harness permissions and sandboxing before removing it."
)

func inspectLegacySafetyHooks(home string, harnesses []string, assets fs.FS) []DoctorCheck {
	var checks []DoctorCheck
	for _, harness := range harnesses {
		target, ok := safetyHookTargetPath(home, harness)
		if !ok {
			continue
		}
		// Isolate inspection failures so a problem in one harness cannot hide
		// a verified hook in another.
		plan, err := planSafetyHookRemovalMode(home, []string{harness}, assets, true)
		if err != nil {
			checks = append(checks, legacySafetyHookFinding(harness, target, err.Error(), "Review the configuration manually.", true))
			continue
		}
		for _, entry := range plan.Entries {
			checks = append(checks, legacySafetyHookFinding(entry.Harness, entry.Target, "", "", false))
		}
		for _, skip := range plan.Skipped {
			if skip.Manual == safetyHookManualMalform && !skip.legacyReference {
				continue
			}
			unverified := skip.Manual == safetyHookManualPath || skip.Manual == safetyHookManualMalform
			checks = append(checks, legacySafetyHookFinding(skip.Harness, skip.Target, skip.Reason, skip.Manual, unverified))
		}
	}
	return checks
}

func legacySafetyHookFinding(harness, location, reason, manual string, unverified bool) DoctorCheck {
	check := DoctorCheck{
		Severity: "WARN",
		Check:    "legacy-safety-hook",
		Harness:  harness,
		Location: location,
		Action:   legacySafetyHookAction,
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
	if manual == "" {
		check.Command = legacySafetyHookCommand
	} else {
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
