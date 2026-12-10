package install

import "time"

type ToklessPhases struct {
	Provider string `json:"provider_phase"`
	Core     string `json:"agent_kit_phase"`
}

type ToklessExpectation struct {
	Mode                     string                   `json:"mode"`
	DesiredTools             []string                 `json:"desired_tools"`
	Harnesses                map[string]string        `json:"harnesses"`
	ProviderVersionEffective string                   `json:"provider_version_effective"`
	ProviderPhase            string                   `json:"provider_phase"`
	AgentKitPhase            string                   `json:"agent_kit_phase"`
	HarnessPhases            map[string]ToklessPhases `json:"harness_phases,omitempty"`
	RecordedAt               string                   `json:"recorded_at"`
}

// Phases also reads records from installers that tracked only the last operation.
func (rec *ToklessExpectation) Phases(harness string) (provider, core string) {
	if phases, ok := rec.HarnessPhases[harness]; ok {
		return phases.Provider, phases.Core
	}
	return rec.ProviderPhase, rec.AgentKitPhase
}

func RecordToklessExpectation(ownershipPath string, harnesses map[string]string, desiredTools []string, providerVersion, providerPhase, agentKitPhase string) error {
	m, err := LoadOwnershipManifest(ownershipPath, "", false)
	if err != nil {
		return err
	}
	if m.Tokless == nil {
		m.Tokless = &ToklessExpectation{Mode: "with-tools"}
	}
	rec := m.Tokless
	if rec.Harnesses == nil {
		rec.Harnesses = map[string]string{}
	}
	if rec.HarnessPhases == nil {
		rec.HarnessPhases = map[string]ToklessPhases{}
	}
	// Preserve legacy phases before overwriting the last operation.
	for harness := range rec.Harnesses {
		provider, core := rec.Phases(harness)
		rec.HarnessPhases[harness] = ToklessPhases{provider, core}
	}
	for harness, agent := range harnesses {
		rec.Harnesses[harness] = agent
		rec.HarnessPhases[harness] = ToklessPhases{providerPhase, agentKitPhase}
	}
	rec.ProviderVersionEffective = providerVersion
	rec.ProviderPhase = providerPhase
	rec.AgentKitPhase = agentKitPhase
	rec.DesiredTools = desiredTools
	rec.RecordedAt = time.Now().UTC().Format(time.RFC3339)
	return SaveOwnershipManifest(ownershipPath, m)
}

func (m *OwnershipManifest) forgetToklessHarnesses(harnesses []string) bool {
	if m.Tokless == nil {
		return false
	}
	changed := false
	for _, h := range harnesses {
		if _, exists := m.Tokless.Harnesses[h]; exists {
			delete(m.Tokless.Harnesses, h)
			delete(m.Tokless.HarnessPhases, h)
			changed = true
		}
	}
	if len(m.Tokless.Harnesses) == 0 {
		m.Tokless = nil
		return true
	}
	return changed
}
