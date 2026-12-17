"""Codex CLI (0.172): its hook speaks the same JSON as Claude Code's (stdin: hook_event_name UserPromptSubmit or
PreToolUse, session_id, cwd, tool_name, tool_input; answer: systemMessage, decision "block", hookSpecificOutput
permissionDecision "deny", or exit 2 with the reason on stderr), and ~/.codex/hooks.json is {"hooks": {Event: [...]}}.
So the conversion is Claude's, with our own entry in Codex's file. Read from the Codex source (hooks crate, schema and
output_parser) on GitHub main, not from a 0.172 tag: shortcut: re-check against 0.172's own tag when one is at hand."""
from . import claude

NAME = "codex"
MARK = "caimander guard codex"  # the command we add; this is how our entries are found again
SETTINGS = "~/.codex/hooks.json"

parse, session_of, respond = claude.parse, claude.session_of, claude.respond


def install_snippet():
    return claude.install_snippet(MARK)


def add(settings):
    return claude.add(settings, MARK)


def remove(settings):
    return claude.remove(settings, MARK)


def side_by_side(settings):
    return claude.side_by_side(settings, MARK)
