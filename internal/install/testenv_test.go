package install

import (
	"os"
	"testing"
)

func TestMain(m *testing.M) {
	for _, key := range []string{
		"CLAUDE_CONFIG_DIR",
		"CODEX_HOME",
		"OPENCODE_CONFIG_DIR",
		"OPENCODE_CONFIG_DIR_V2",
		"XDG_CONFIG_HOME",
	} {
		_ = os.Unsetenv(key)
	}
	os.Exit(m.Run())
}
