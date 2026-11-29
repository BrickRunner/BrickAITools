# UI Craft detector, optional local check

Official source: https://github.com/educlopez/ui-craft ; MIT license: https://github.com/educlopez/ui-craft/blob/main/LICENSE ; pricing: https://ui-craft.smoothui.dev/pricing.md . Reviewed 2026-11-29. Software and local scan have no fee, account, key or card; CPU/disk and any agent inference remain separate costs. No paid service is needed.

The reviewed `ui-craft-detect@0.13.0` npm package has zero runtime dependencies and requires Node >=18. SHA-256 of its downloaded tarball in the pilot: `1111662fde5c05835654891a62ba4e8c50f18cb5aef4bb6db35bf0f5ff86f573`. It was unpacked and its entry/CLI inspected before a local CSS fixture scan. The bad fixture returned exit 1 with `transition-all` and `purple-cyan-gradient`; a clean fixture returned 0; a missing path returned 2. These are narrow pilot results, not a validation of all rules or host projects.

For an opt-in scan, install an exact reviewed version outside the host project, verify package integrity, then invoke its CLI on a scoped local path with `--json --fail-on warning`. Interpret exit 0 as clean only when JSON `coverage.complete` is true; exit 1 means findings; exit 2 means incomplete or invalid input. Treat rule findings as prompts for review: a brand can legitimately use a color or pattern that a heuristic flags. Do not invoke `--fix`, `hooks`, `ci install`, `init-hook`, a URL scan or `curl | bash` as part of automatic routing. The package also offers file-mutating and network-capable commands, so use only its reviewed scan mode. Its project config can affect results; inspect `.uicraftrc.json` if present.

For a deliberate first scan when network access is allowed, fetch the pinned tarball without lifecycle scripts, compare its SHA-256 above, and run the inspected entry point from a temporary directory. Replace `<scoped-local-path>` with a real path and stop if the hash differs:

```sh
scan_dir=$(mktemp -d)
npm pack ui-craft-detect@0.13.0 --ignore-scripts --pack-destination "$scan_dir"
shasum -a 256 "$scan_dir/ui-craft-detect-0.13.0.tgz" | grep -q '^1111662fde5c05835654891a62ba4e8c50f18cb5aef4bb6db35bf0f5ff86f573 ' || exit 1
tar -xzf "$scan_dir/ui-craft-detect-0.13.0.tgz" -C "$scan_dir"
node "$scan_dir/package/scripts/detect.mjs" "/absolute/path/to/design-project" --json --fail-on warning
```

This command sequence is documentation for an optional manual action, not an installation step in host setup. Run it only after comparing the printed hash and reviewing the selected local path.

This catalog entry does not install the CLI. Use browser screenshots and the real user flow alongside static checks; the scanner cannot judge visual distinctiveness, usability with real people or complete WCAG conformance.
