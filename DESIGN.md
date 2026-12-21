# SWM terminal interface

## Direction

An operational workspace, not a dashboard: navigation and active work occupy the terminal, while directory metadata appears only on request. The screen uses the full terminal without trying to change the terminal emulator's window state.

## Layout

A compact top row holds search and the pane count. Domain filters follow. In wide terminals, the directory list leads on the left; a right sidebar contains managed sessions and, on request, a padded scrollable inspection panel. Under 100 columns the areas stack vertically. Both lists remain independently navigable. A status line and keyboard footer provide feedback.

## Interaction

Focus, selection, and session state must remain legible with a keyboard. Search and pane-count fields retain ordinary text editing. Directory actions use the selected count, initially 2 and restricted to 1–4; session attach never changes the layout. Discovery and session refreshes are independent. Errors identify the failing operation.

## Visual system

Use a dark navy terminal ground with a higher-contrast surface for lists, pale text, and a restrained mint accent for focus and selection. Avoid decorative chrome and reserve space for actual projects and sessions.
