package repomap

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"

	"github.com/curedbylethe/agent-kit/internal/fsx"
)

var unsafePrefix = regexp.MustCompile(`[^A-Za-z0-9._-]+`)

// Write publishes a private output, refusing to clobber unless force is set.
func Write(report, repoName, output string, force bool) (string, error) {
	if output == "" {
		prefix := strings.Trim(unsafePrefix.ReplaceAllString(repoName, "-"), ".-")
		if prefix == "" {
			prefix = "repo"
		}
		return writeTemp("", prefix+"-arch-map-*.html", report)
	}
	info, err := os.Lstat(output)
	switch {
	case err == nil && info.Mode()&os.ModeSymlink != 0:
		return "", fmt.Errorf("Refusing to write to symlink output path: %s", output)
	case err == nil && info.IsDir():
		return "", fmt.Errorf("Output path is a directory: %s", output)
	case err == nil && !force:
		return "", overwriteError(output)
	case err != nil && !errors.Is(err, os.ErrNotExist):
		return "", err
	}
	dir, _ := filepath.Split(output)
	if dir == "" {
		dir = "."
	}
	if err := os.MkdirAll(dir, 0777); err != nil {
		return "", err
	}
	if force {
		if err := fsx.AtomicWrite(output, []byte(report), 0600); err != nil {
			return "", err
		}
		return output, nil
	}
	temp, err := writeTemp(dir, ".agent-kit-map-*.tmp", report)
	if err != nil {
		return "", err
	}
	defer os.Remove(temp)
	if err := os.Link(temp, output); err != nil {
		if errors.Is(err, os.ErrExist) {
			return "", overwriteError(output)
		}
		return "", err
	}
	return output, nil
}

func overwriteError(output string) error {
	return fmt.Errorf("Refusing to overwrite existing output file: %s (pass --force to overwrite)", output)
}

func writeTemp(dir, pattern, report string) (string, error) {
	file, err := os.CreateTemp(dir, pattern)
	if err != nil {
		return "", err
	}
	name := file.Name()
	err = file.Chmod(0600)
	if err == nil {
		_, err = file.WriteString(report)
	}
	if err == nil {
		err = file.Sync()
	}
	err = errors.Join(err, file.Close())
	if err != nil {
		return "", errors.Join(err, os.Remove(name))
	}
	return name, nil
}
