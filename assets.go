package engentic

import "embed"

// Assets contains the version and runtime files from the same checkout.
//
//go:embed VERSION skills contracts rules schemas hooks adapters
var Assets embed.FS

// Version is the verbatim contents of VERSION.
//
//go:embed VERSION
var Version string
