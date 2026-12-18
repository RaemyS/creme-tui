@AGENTS.md

## Hinweise für Claude Code

- Vor jeder Änderung an Plugins/Themes Abschnitte 3–6 oben beachten. Fertig ist es erst, wenn
  `uv run pytest --cov` und `uv run creme check` grün sind.
- Shell ist PowerShell/Git Bash unter Windows. Für Tests nie den echten Vault
  (`C:\Projects\git\Obsidian\Notes`) und nie das echte `%APPDATA%\creme` verwenden: Die Tests setzen
  `CREME_HOME` automatisch auf ein temporäres Verzeichnis.
