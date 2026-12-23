## ADDED Requirements

### Requirement: Pinned key dashboard header

The header of `/key-dashboard` SHALL stay at the top of the viewport, above the page content, while the page scrolls, including before a key is entered. An element that receives keyboard focus MUST NOT be scrolled to a position hidden under the header.

#### Scenario: Scroll a long page

- **WHEN** a holder scrolls any tab at a desktop, tablet, or phone width
- **THEN** the header stays in view and its controls remain usable

#### Scenario: Move focus back to scrolled content

- **WHEN** a holder presses Tab from the header while the next control has been scrolled out of view
- **THEN** that control is shown in full below the header
