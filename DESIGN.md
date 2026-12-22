# SWM terminal interface

## Direction

An operational workspace, not a dashboard: navigation and active work occupy the terminal, while directory metadata appears only on request. The screen uses the full terminal without trying to change the terminal emulator's window state.

## Layout

In wide terminals, the left column groups search, pane count, domain filters, and the directory list. A right sidebar starts alongside those controls and contains managed sessions and, on request, a padded scrollable inspection panel. Under 100 columns the areas stack vertically. Both lists remain independently navigable. A status line and keyboard footer provide feedback.

## Interaction

Focus, selection, and session state must remain legible with a keyboard. Search and pane-count fields retain ordinary text editing. Directory actions use the selected positive pane count, initially the configured default (2 unless overridden); the bordered pane control supports direct editing and increment/decrement buttons. Session attach never changes the layout. Discovery and session refreshes are independent. Errors identify the failing operation.

## Visual system

Use a dark navy terminal ground with pale text and a restrained mint accent. Avoid decorative chrome and reserve space for actual projects and sessions.

### Box roles

All four roles use the same `#101923` surface and pale text. Textual CSS classes define the reusable treatment:

- `.box-input`: editable controls; a muted border becomes mint on focus. The terminals stepper shares the treatment with search.
- `.box-selection`: directory and session lists; `.box-title` matches the muted blue border. The focused list changes its heading and border to mint, while its highlighted row uses a dark blue selection. Focus does not tint the list background.
- `.box-info`: read-only directory and system information; the same border, surface, and muted heading as an unfocused selection box. System Status is selectable, uses the selection focus treatment, and exposes its error shortcut when focused; directory information remains non-interactive.
- `.box-modal`: temporary dialogs use the shared surface and a mint border. Source, path, errors, and keyboard-shortcuts dialogs use a full-width mint `.box-title` matching the border; their contents share a consistent inset. Textual's built-in command palette receives matching colors, a bounded width, and a single input border through scoped selectors because its internal widgets are framework-owned.

Headings and body spacing remain compact and use whole terminal cells. Long directory headings truncate rather than displace adjacent content. Below 100 columns the main panels stack in a single vertically scrollable area. Directory and session lists and information panels grow with their content, without nested vertical scrolling; keyboard focus and the selected list row remain visible. System Status stays in the stack and Tab cycle, and its modal remains available with access to errors. Modal controls retain their keyboard behavior.
