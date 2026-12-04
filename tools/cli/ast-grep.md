# ast-grep: structural AST search and codemods

Official repository and MIT license: https://github.com/ast-grep/ast-grep . Reviewed 2026-12-04. `ast-grep` (`sg`) performs structural AST search, lint matching, and deterministic multi-file codemods across Python, TypeScript, JavaScript, Rust, Go, and other tree-sitter languages without consuming LLM tokens for mechanical rewrites.

Use `sg run` or `sg scan` locally on workspace source files after confirming the CLI is installed. BrickAITools does not install or download `ast-grep` automatically. Preview rewrites before applying them (`--update-all` only after reviewing matches), and run tests after any codemod.
