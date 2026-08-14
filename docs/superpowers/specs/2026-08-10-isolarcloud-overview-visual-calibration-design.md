# iSolarCloud Overview Visual Calibration Design

## Goal

Bring the existing Overview page closer to the supplied iSolarCloud WEB 3.0 reference, with the central energy-flow scene as the primary visual and with the full dashboard fitting a 1560 x 816 large-screen viewport.

## Scope

- Keep the current four-page navigation: Overview, PV, ES, and Strategy.
- Modify only the Overview presentation and its local fixture model.
- Preserve the values shown in the reference image.
- Do not add backend calls, real device control, charging piles, V2G, or frontend benefit calculations.

## Layout

- Use a compact 50 px header.
- Use a three-column dashboard with restrained side columns and a dominant center stage.
- Preserve unframed information sections and the dark iSolarCloud visual language.
- Fit the complete left and right columns above the bottom page switcher at the target viewport.
- Scale down headings, chart heights, fault ring, contribution rows, and bottom navigation to match the reference density.

## Energy-Flow Scene

- Use one shared 720 x 430 coordinate system for devices, labels, and flow paths.
- Present four devices with a consistent isometric industrial style: grid towers, factory/load, PV array, and battery cabinets.
- Keep inactive network branches muted gray.
- Show active cyan flow from Grid to the shared bus and from ES to the shared bus, then onward to Load.
- Keep the PV branch inactive because the displayed PV power is 0 W.
- Animate active paths with directional dashes and moving particles.
- Keep SOC beside the storage cabinets without overlapping the model.

## Data Boundary

The page uses fixed prototype fixtures. Active path state is declared in the fixture model; it is not derived through authoritative energy-balance calculations in the browser.

## Verification

- Unit tests protect active and inactive energy-flow semantics.
- The production build must complete.
- Browser inspection must confirm all four devices, active paths, labels, charts, and page tabs render without incoherent overlap.
- Visual comparison is performed at the available in-app preview size and against the supplied 1560 x 816 reference.
