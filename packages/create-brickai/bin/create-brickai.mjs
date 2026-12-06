#!/usr/bin/env node
/**
 * Safe Node ESM initializer wrapper around `brickai init` / `python3 -m brickai.cli init`.
 */

import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { delimiter, dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const VERSION = "3.3.0";
const VALID_HOSTS = new Set(["all", "claude", "codex", "gemini", "opencode"]);
const VALID_PROFILES = new Set(["auto", "minimal", "fullstack", "creative", "ai-app"]);

function printHelp() {
  const lines = [
    `create-brickai v${VERSION}`,
    "",
    "Usage:",
    "  npx create-brickai [target] [options]",
    "",
    "Options:",
    "  --host <host>         Target host entry: all | claude | codex | gemini | opencode (default: all)",
    "  --profile <profile>   Domain profile: auto | minimal | fullstack | creative | ai-app (default: auto)",
    "  --dry-run             Preview planned files without writing",
    "  --apply               Write host entries and MCP configuration files",
    "  --target <dir>        Target project directory (default: .)",
    "  --toolkit-dir <dir>   BrickAITools directory path relative to target",
    "  --full-index          Use expanded host instruction index",
    "  --json                Emit structured JSON output",
    "  -h, --help            Show this help message",
    "  -v, --version         Show wrapper version",
  ];
  process.stdout.write(`${lines.join("\n")}\n`);
}

function fail(message, code = 2) {
  process.stderr.write(`create-brickai: ${message}\n`);
  process.exit(code);
}

function parseCliArgs(argv) {
  const forwarded = [];
  let hasTargetFlag = false;
  let positionalTarget = null;

  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];

    if (arg === "-h" || arg === "--help") {
      return { action: "help", forwarded: [] };
    }
    if (arg === "-v" || arg === "--version") {
      return { action: "version", forwarded: [] };
    }

    if (arg === "--dry-run" || arg === "--apply" || arg === "--full-index" || arg === "--json") {
      forwarded.push(arg);
      continue;
    }

    const valueFlags = ["--host", "--profile", "--target", "--toolkit-dir"];
    let matchedFlag = null;
    let flagValue = null;

    for (const flag of valueFlags) {
      if (arg === flag) {
        matchedFlag = flag;
        if (i + 1 >= argv.length) {
          fail(`missing value for ${flag}`);
        }
        flagValue = argv[i + 1];
        i += 1;
        break;
      }
      if (arg.startsWith(`${flag}=`)) {
        matchedFlag = flag;
        flagValue = arg.slice(flag.length + 1);
        break;
      }
    }

    if (matchedFlag !== null) {
      if (!flagValue) {
        fail(`invalid value for ${matchedFlag}: ${flagValue ?? ""}`);
      }
      if ((matchedFlag === "--host" || matchedFlag === "--profile") && flagValue.startsWith("-")) {
        fail(`invalid value for ${matchedFlag}: ${flagValue}`);
      }
      if (matchedFlag === "--host" && !VALID_HOSTS.has(flagValue)) {
        fail(`unknown --host '${flagValue}' (expected: ${Array.from(VALID_HOSTS).join(", ")})`);
      }
      if (matchedFlag === "--profile" && !VALID_PROFILES.has(flagValue)) {
        fail(`unknown --profile '${flagValue}' (expected: ${Array.from(VALID_PROFILES).join(", ")})`);
      }
      if (matchedFlag === "--target") {
        hasTargetFlag = true;
      }
      forwarded.push(matchedFlag, flagValue);
      continue;
    }

    if (arg.startsWith("-")) {
      fail(`unknown option: ${arg}`);
    }

    if (positionalTarget !== null) {
      fail(`unexpected extra positional argument: ${arg}`);
    }
    positionalTarget = arg;
  }

  if (positionalTarget !== null) {
    if (hasTargetFlag) {
      fail("cannot specify both positional target and --target");
    }
    forwarded.push("--target", positionalTarget);
  }

  return { action: "run", forwarded };
}

function canRun(cmd, args, extraEnv) {
  const probe = spawnSync(cmd, args, {
    stdio: "ignore",
    shell: false,
    env: extraEnv ? { ...process.env, ...extraEnv } : process.env,
  });
  return !probe.error && probe.status === 0;
}

function runCommand(cmd, args, extraEnv) {
  const result = spawnSync(cmd, args, {
    stdio: "inherit",
    shell: false,
    env: extraEnv ? { ...process.env, ...extraEnv } : process.env,
  });
  if (result.error) {
    fail(`failed to execute '${cmd}': ${result.error.message}`, 1);
  }
  if (result.signal) {
    fail(`'${cmd}' terminated by signal ${result.signal}`, 1);
  }
  process.exit(result.status ?? 0);
}

function main() {
  const parsed = parseCliArgs(process.argv.slice(2));
  if (parsed.action === "help") {
    printHelp();
    process.exit(0);
  }
  if (parsed.action === "version") {
    process.stdout.write(`create-brickai ${VERSION}\n`);
    process.exit(0);
  }

  const initArgs = ["init", ...parsed.forwarded];

  if (canRun("brickai", ["--version"])) {
    runCommand("brickai", initArgs);
    return;
  }

  const pythonCandidates = ["python3", "python"];
  for (const pyCmd of pythonCandidates) {
    if (canRun(pyCmd, ["-m", "brickai.cli", "--version"])) {
      runCommand(pyCmd, ["-m", "brickai.cli", ...initArgs]);
      return;
    }
  }

  const here = dirname(fileURLToPath(import.meta.url));
  const localRoots = [
    resolve(process.cwd(), "BrickAITools"),
    resolve(here, "../../.."),
  ];
  for (const candidateRoot of localRoots) {
    if (existsSync(resolve(candidateRoot, "brickai/cli.py"))) {
      for (const pyCmd of pythonCandidates) {
        if (canRun(pyCmd, ["--version"])) {
          runCommand(pyCmd, ["-m", "brickai.cli", ...initArgs], {
            PYTHONPATH: process.env.PYTHONPATH
              ? `${candidateRoot}${delimiter}${process.env.PYTHONPATH}`
              : candidateRoot,
          });
          return;
        }
      }
    }
  }

  fail(
    "BrickAITools CLI ('brickai') or Python package ('brickai.cli') not found. " +
      "Install via 'pip install brickai' or 'brew install brickai'.",
    1,
  );
}

main();
