"""Codex CLI (0.172): its hook speaks the same JSON as Claude Code's (stdin: hook_event_name UserPromptSubmit or
PreToolUse, session_id, cwd, tool_name, tool_input; answer: systemMessage, decision "block", hookSpecificOutput
permissionDecision "deny" or additionalContext, or exit 2 with the reason on stderr), and ~/.codex/hooks.json is
{"hooks": {Event: [...]}}. So the conversion is Claude's, with our own entry (`... -m caimander guard codex`) in Codex's
file. Read from the Codex source (hooks crate, schema and output_parser) on GitHub main, not from a 0.172 tag:
shortcut: re-check against 0.172's own tag when one is at hand."""
from . import claude

NAME = "codex"
MARK = "caimander guard codex"  # what is written when no command is given
SETTINGS = "~/.codex/hooks.json"
NOTE = "guard.codex_trust"  # said on its line of `status`
BY_CWD = True  # a Codex session has no status file: its project is the one its working directory is in

parse, parse_partial, session_of, respond = claude.parse, claude.parse_partial, claude.session_of, claude.respond


def install_snippet(command=MARK):
    return claude.install_snippet(command)


def is_ours(command):
    return claude.is_ours(command, NAME)


def commands(settings):
    return claude.commands(settings, NAME)


def add(settings, command=MARK):
    return claude.add(settings, command, NAME)


def remove(settings):
    return claude.remove(settings, NAME)


def side_by_side(settings):
    return claude.side_by_side(settings, NAME)
