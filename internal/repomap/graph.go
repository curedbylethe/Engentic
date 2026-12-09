package repomap

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strconv"
	"strings"

	"github.com/curedbylethe/agent-kit/internal/pycompat"
)

type Graph struct {
	Repo   string   `json:"repo"`
	Head   string   `json:"head_sha"`
	Nodes  []Module `json:"nodes"`
	Edges  []Edge   `json:"edges"`
	Cycles []string `json:"cycles"`
}

type Module struct {
	ID        string   `json:"id"`
	FileCount int      `json:"file_count"`
	NodeCount int64    `json:"node_count"`
	Languages []string `json:"languages"`
	Files     []string `json:"files"`
}

type Edge struct {
	From     string   `json:"from"`
	To       string   `json:"to"`
	Kind     string   `json:"kind"`
	Count    int      `json:"count"`
	Evidence []string `json:"evidence"`
}

func moduleOf(path string) string {
	// PurePosixPath drops repeated slashes and "." but preserves "..".
	var parts []string
	if strings.HasPrefix(path, "/") {
		root := "/"
		if strings.HasPrefix(path, "//") && !strings.HasPrefix(path, "///") {
			root = "//"
		}
		parts = append(parts, root)
	}
	for part := range strings.SplitSeq(path, "/") {
		if part != "" && part != "." {
			parts = append(parts, part)
			if len(parts) == 2 {
				break
			}
		}
	}
	if len(parts) < 2 {
		return "(root)"
	}
	switch parts[0] {
	case "src", "crates", "packages", "apps":
		return strings.Join(parts, "/")
	default:
		return parts[0]
	}
}

func query(sqlite, db, sql string, rows any) error {
	cmd := exec.Command(sqlite, "-batch", "-bail", "-init", os.DevNull, "-readonly", "-json", db, sql)
	output, err := cmd.Output()
	if err != nil {
		var exit *exec.ExitError
		if errors.As(err, &exit) && len(exit.Stderr) > 0 {
			detail := strings.TrimSpace(string(exit.Stderr))
			if strings.Contains(detail, "unable to open database file") {
				return fmt.Errorf("read CodeGraph index with sqlite3: %s. Check index permissions. For a WAL index, put a sqlite3 build with read-only WAL support on PATH", detail)
			}
			return fmt.Errorf("read CodeGraph index with sqlite3: %s", detail)
		}
		return fmt.Errorf("run sqlite3: %w", err)
	}
	// SQLite emits no JSON for a SELECT with zero rows.
	if len(bytes.TrimSpace(output)) == 0 {
		return nil
	}
	if err := json.Unmarshal(output, rows); err != nil {
		return fmt.Errorf("decode CodeGraph index from sqlite3: %w", err)
	}
	return nil
}

// Load reads the CodeGraph index and collects optional Git metadata.
func Load(repo string) (Graph, error) {
	db := filepath.Join(repo, ".codegraph", "codegraph.db")
	info, err := os.Stat(db)
	if errors.Is(err, os.ErrNotExist) || (err == nil && !info.Mode().IsRegular()) {
		return Graph{}, fmt.Errorf("Missing Codegraph index: %s. Run `codegraph init` first.", db)
	}
	if err != nil {
		return Graph{}, err
	}
	sqlite, err := exec.LookPath("sqlite3")
	if err != nil {
		return Graph{}, errors.New("Install sqlite3 (with -json support) and make it available on PATH")
	}
	codegraph, err := exec.LookPath("codegraph")
	if err != nil {
		return Graph{}, errors.New("Install CodeGraph and make the codegraph command available on PATH")
	}

	var files []struct {
		Path      string
		Language  string
		NodeCount int64 `json:"node_count"`
	}
	var nodes []struct {
		ID   string
		Path string `json:"file_path"`
	}
	var edges []struct {
		Source, Target, Kind string
		Line                 int64
	}
	if err := query(sqlite, db, "SELECT path, language, node_count FROM files ORDER BY path", &files); err != nil {
		return Graph{}, err
	}
	if err := query(sqlite, db, "SELECT id, file_path FROM nodes", &nodes); err != nil {
		return Graph{}, err
	}
	if err := query(sqlite, db, "SELECT source, target, kind, line FROM edges", &edges); err != nil {
		return Graph{}, err
	}

	graph := Graph{Repo: filepath.Base(repo), Head: "uncommitted", Nodes: []Module{}, Edges: []Edge{}, Cycles: []string{}}
	if repo == string(filepath.Separator) {
		graph.Repo = ""
	}
	modules := make(map[string]*Module)
	for _, file := range files {
		id := moduleOf(file.Path)
		mod := modules[id]
		if mod == nil {
			mod = &Module{ID: id, Languages: []string{}}
			modules[id] = mod
		}
		mod.FileCount++
		mod.NodeCount += file.NodeCount
		if file.Language != "" && !slices.Contains(mod.Languages, file.Language) {
			mod.Languages = append(mod.Languages, file.Language)
		}
		if len(mod.Files) < 30 {
			mod.Files = append(mod.Files, file.Path)
		}
	}
	for _, mod := range modules {
		slices.Sort(mod.Languages)
		graph.Nodes = append(graph.Nodes, *mod)
	}
	slices.SortFunc(graph.Nodes, func(a, b Module) int { return strings.Compare(a.ID, b.ID) })

	paths := make(map[string]string, len(nodes))
	for _, node := range nodes {
		paths[node.ID] = node.Path
	}
	type edgeKey struct{ from, to, kind string }
	positions := make(map[edgeKey]int)
	for _, edge := range edges {
		source, target := paths[edge.Source], paths[edge.Target]
		if source == "" || target == "" {
			continue
		}
		from, to := moduleOf(source), moduleOf(target)
		if from == to {
			continue
		}
		key := edgeKey{from, to, edge.Kind}
		i, found := positions[key]
		if !found {
			i = len(graph.Edges)
			positions[key] = i
			graph.Edges = append(graph.Edges, Edge{From: from, To: to, Kind: edge.Kind})
		}
		aggregated := &graph.Edges[i]
		aggregated.Count++
		evidence := source
		if edge.Line != 0 {
			evidence += ":" + strconv.FormatInt(edge.Line, 10)
		}
		if len(aggregated.Evidence) < 5 && !slices.Contains(aggregated.Evidence, evidence) {
			aggregated.Evidence = append(aggregated.Evidence, evidence)
		}
	}
	slices.SortStableFunc(graph.Edges, func(a, b Edge) int {
		if a.Count != b.Count {
			return b.Count - a.Count
		}
		if a.From != b.From {
			return strings.Compare(a.From, b.From)
		}
		return strings.Compare(a.To, b.To)
	})

	cycles, err := exec.Command(codegraph, "cycles", repo).Output()
	var exit *exec.ExitError
	if errors.As(err, &exit) {
		lines, err := pycompat.SplitLines(string(cycles))
		if err != nil {
			return Graph{}, fmt.Errorf("decode codegraph cycles: %w", err)
		}
		for _, line := range lines {
			if line = pycompat.PythonTrim(line); line != "" {
				graph.Cycles = append(graph.Cycles, line)
			}
		}
	} else if err != nil {
		return Graph{}, fmt.Errorf("run codegraph cycles: %w", err)
	}
	if head, err := exec.Command("git", "-C", repo, "rev-parse", "--short", "HEAD").Output(); err == nil {
		if sha := pycompat.PythonTrim(string(head)); sha != "" {
			graph.Head = sha
		}
	}
	return graph, nil
}
