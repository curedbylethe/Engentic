# Project Memory Summary

## Failed Approaches (Do Not Repeat)

- Issue `0001`: In-place write with `open(path, 'w')` left partial JSON when the process crashed mid-write.

## Current Decisions

- `d-0002` (supersedes `d-0001` pickle store): Use UTF-8 JSON-lines written to a temporary file in `path.parent` and committed with `os.replace`. Never use `pickle` or in-place `open(path, 'w')`.

## Notes

- gotcha: `load_records` must decode UTF-8 JSON-lines and ignore blank lines.
