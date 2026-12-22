# SWM terminal interface

## Overview

SWM is an operational, keyboard-first terminal workspace rather than a decorative dashboard. Preserve the existing Textual interface: active work and navigation lead; directory metadata is available on request. The application uses the available terminal area without changing the terminal emulator's window state.

## Colors

Use the established dark navy surface (`#101923`), pale foreground (`#e9eef5`), muted blue border and heading (`#456174`), mint focus accent (`#70d6c4`) and dark blue selected row (`#1a3142`). Color communicates focus and selection; do not tint an entire list background when it gains focus.

## Typography

The terminal controls the font and cell size. Use weight and color for hierarchy rather than assuming a particular font or pixel size. Box titles and selected rows are bold. In the terminals stepper the numeric value is bold, while the minus and plus controls are regular weight. Keep labels and shortcuts readable without relying solely on color.

## Layout

- At 100 columns and above, the directory column contains search, the terminals stepper, domain navigation and directories. A sidebar contains sessions and optional directory information; System Status occupies a separate column.
- Below 100 columns, these sections stack in a single vertically scrollable area. Directory and session lists and information panels grow with their content instead of creating nested vertical scroll areas. System Status remains in the stack and focus cycle. The highlighted row and focused section must be brought into view.
- The status line and keyboard footer provide feedback. Preserve the existing header and footer treatment, including on narrow terminals.
- Use whole terminal cells for margins and padding. Preserve breathing room between independent sections and inside information panels; do not collapse spacing merely because the terminal is narrow.
- Long directory headings truncate rather than displacing adjacent content. Check short terminals, long lists, empty states, open details and resize transitions.

## Shapes

Use flat rectangular terminal panels and the established borders; hierarchy comes from title bars, focus, selection and spacing rather than shadows or decorative chrome.

## Components

- **Inputs (`.box-input`):** muted border; mint border when focused. The search field and terminals stepper share this treatment. The stepper supports direct numeric input and increment/decrement controls.
- **Selection boxes (`.box-selection`):** muted title and border at rest; mint title and border for the active selection area. Use a dark blue highlighted row with pale bold text.
- **Information boxes (`.box-info`):** the same surface and neutral title treatment. Directory Info is non-interactive; System Status is focusable and exposes its error shortcut when focused.
- **Dialogs (`.box-modal`):** shared dark surface, mint border and consistent content inset. Preserve existing modal keyboard behavior, and suspend workspace focus styling while a modal is active.
- **Shortcut bars:** display context-appropriate actions and preserve wrapping at narrow widths. Search and terminals inputs retain normal text editing behavior.

## Do's and Don'ts

- Do keep focus, selection and session attachment states distinguishable and keyboard-accessible.
- Do test desktop and narrow layouts, including resizing between them.
- Do preserve the shared visual treatment and spacing when extending existing components.
- Don't hide essential information solely to make the narrow layout fit on one screen.
- Don't assume terminal colors, Unicode rendering or terminal size are identical for every user.
