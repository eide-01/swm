# Product

<!-- impeccable:product-schema 1 -->

## Platform

Terminal application: a keyboard-first Textual TUI and a Typer CLI, running in a terminal on the user's machine.

## Users

People who work across local or SSH-accessible projects and need to find a directory, start a shell or coding agent, and return to existing work efficiently.

## Product Purpose

SWM — SSH Workspace Manager — discovers configured directories and opens or resumes persistent tmux workspaces on the selected source. Search, opening and resuming are primary; directory inspection and source health are supporting tasks.

## Operating Context

Users configure one or more local or SSH sources and select one at a time. SSH operation relies on an existing OpenSSH setup and remote tools; local sources use the local environment. The full-screen TUI is primarily keyboard-operated; the CLI also supports scripted use. The application does not manage SSH credentials.

## Capabilities and Constraints

- Discover directories under an absolute root, in domain-based or flat layouts, with optional inclusion and exclusion filters.
- Search and navigate directories; open a shell or a configurable single-executable coding agent in a persistent tmux session.
- List and attach to managed sessions independently of discovery, including sessions whose directories are no longer discovered. Shell and different agent sessions remain separate.
- Open an accessible absolute or home-relative path on a configured source, including outside the discovery root.
- Configure a positive terminal count and rows per column. Reuse an existing workspace without removing its panes; attaching must not create or resize a session.
- Inspect shallow directory metadata and view source system status when supported; refresh directory discovery and sessions independently.
- Support single and named source configurations, global settings and per-source overrides. Validate changes before applying them; configuration edits require restart.

## Brand Commitments

The product is named SWM — SSH Workspace Manager. It is an operational workspace tool, not a server-administration dashboard.

## Product Principles

- Prioritize finding, opening and resuming work over secondary information.
- Make sessions, focus, selection, failures and attachment state understandable.
- Preserve a fast keyboard-first flow on both narrow and wide terminals.
- Avoid unexpected creation, destruction or resizing of sessions.
- Share application behavior between the TUI and CLI, and keep user credentials outside SWM.
