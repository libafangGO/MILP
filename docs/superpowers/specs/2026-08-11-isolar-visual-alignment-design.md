# iSolar Visual Alignment Design

**Date:** 2026-08-11  
**Status:** Approved direction, pending written-spec review  
**Scope:** Restyle the active three-screen frontend to closely match the local reference at `http://127.0.0.1:5196/` without changing page structure, APIs, or numerical ownership.

## 1. Objective

Keep the existing three pages and their business information:

- `#/overview` 运行概览
- `#/coordination` 能源协同
- `#/strategy` 智能策略

Replace the current framed operations-dashboard appearance with the visual language of the iSolar reference: an immersive charcoal canvas, unframed side analytics, a dominant equipment scene, restrained translucent surfaces, fine chart strokes, a compact trapezoid title, and floating pill navigation.

## 2. Non-Goals

- No API, field, calculation, strategy, or MILP behavior changes.
- No new business modules or page routes.
- No alarm center, real equipment control, emergency strategy, or rolling optimization.
- No copied hard-coded values from the reference project.
- No loss of loading, empty, error, stale, narrow-screen, or reduced-motion states.

## 3. Visual Diagnosis

The active frontend differs from the reference because it uses bordered panels as the primary page structure, an edge-to-edge six-cell KPI table, a rectangular bottom navigation bar, and a comparatively flat background. The reference instead relies on open spatial composition:

- Analytics sit directly on the canvas with headings, charts, and light local surfaces rather than enclosing cards.
- The center equipment illustration is the first visual focus.
- A radial center lift separates content from the background without panel outlines.
- The KPI group floats above the central scene as a translucent ribbon.
- Navigation is a small centered capsule detached from the page edges.
- Typography and chart chrome are smaller and quieter.

## 4. Shared Shell

### Background

Use the same layered charcoal treatment as the reference: a restrained radial center lift, very soft edge darkening, and a faint directional highlight. This is a continuous page canvas, not a collection of section backgrounds. No decorative orbs or colored bokeh elements are introduced.

### Header

Reduce the header to approximately 48-52 px. Keep the ENERGY AI brand on the left, place the park name inside a centered trapezoid title plate, and retain simulation time, weather, full-screen, and refresh controls on the right. The title plate uses subtle gray translucency and angled lower corners.

### Navigation

Replace the full-width bottom bar with a centered floating capsule containing the three page names. The active item uses a silver translucent fill and soft highlight, matching the reference. Icons are removed from the capsule to preserve the reference's quiet text-led navigation.

### Page Canvas

Desktop pages use three visual zones with generous gaps and no enclosing page-level panels. Section headings float above their content. Local backgrounds are allowed only for compact KPI ribbons, strategy selectors, contribution rows, status chips, and actionable state messages.

## 5. Component Restyling

### KPI Presentation

Do not use a six-cell bordered table. Each page keeps its six values, split into two floating three-item ribbons or one centered six-item translucent ribbon depending on available width. Items are separated by faint vertical rules. Values remain prominent but stay within 18-22 px.

### Analytics Sections

Existing `Panel` sections become unframed visual blocks:

- No outer border or solid card background.
- Compact 14 px heading with 8-12 px spacing.
- Charts and metric rows sit directly beneath the heading.
- Metric rows use faint separators only when needed for scanning.
- Small repeated values may use translucent contribution rows similar to the reference.

### Charts

Apply one shared iSolar chart theme:

- Transparent background.
- Thin 1.2-1.6 px lines.
- Dashed low-contrast grid lines.
- Small 8-10 px axis and legend text.
- Legends at the bottom where space permits.
- Restrained purple, green, blue, and cyan series colors matching the reference.
- Soft area fills only for primary PV/storage series.
- Light tooltip surface with dark text.

No numerical series or units are changed.

### Energy Flow

The existing equipment bitmap becomes a large unframed central scene. Device values use simple anchored labels with fine vertical guide lines, not bordered node cards. Power paths use SVG guides plus animated cyan dash segments and particles, following the reference's path treatment. The flow direction still comes exclusively from backend values and the signed storage-power convention.

### States

Loading and error states inherit the same canvas. Empty and stale messages use compact translucent strips instead of large cards. Existing retry and refresh behavior remains unchanged.

## 6. Page-Specific Composition

### 运行概览

- Left column: benefit summary and 30-day simulated benefit chart as unframed blocks.
- Center: floating KPI ribbon, dominant equipment scene, live power labels.
- Right column: recommended strategy and today's energy totals using compact metric rows.
- Power trend remains across the lower center/right area but loses its bordered container.

### 能源协同

- Left: PV operating summary and PV allocation.
- Center: dominant synchronized power/SOC chart with a small floating KPI ribbon above.
- Right: storage operation and grid interaction.
- The lower analysis band becomes three open blocks rather than three cards.

### 智能策略

- Left: four translucent strategy selector rows.
- Center: selected-strategy description, MILP flow, and dominant power/SOC chart.
- Right: outcome summary and exact solver values.
- The execution timeline becomes a floating segmented strip above the bottom navigation.
- Profiles without stored results retain their explicit empty state.

## 7. Responsive Behavior

At wide desktop sizes, preserve the immersive three-column composition. At medium widths, reduce gaps and illustration scale before changing column structure. At narrow widths, stack sections in business reading order, keep the bottom capsule fixed, and allow vertical scrolling without horizontal overflow. The desktop minimum remains optimized for large-screen display, while the narrow mode remains readable rather than attempting a scaled-down desktop canvas.

## 8. Verification

- Existing frontend route and sign-convention tests remain green.
- TypeScript typecheck and production build pass.
- Backend tests remain unchanged and green because no data behavior changes.
- Browser comparison checks cover 5196 and all three active pages at the same desktop viewport.
- Verify no outer panel grid dominates the first viewport.
- Verify the central scene or central chart is the first visual focus on every page.
- Verify charts contain painted pixels, navigation switches all pages, and strategy selection still works.
- Verify 390 x 844 has no horizontal overflow and all controls remain reachable.
- Verify reduced-motion disables flow animation.

## 9. Acceptance Criteria

The result is accepted when the three active pages are immediately recognizable as members of the same design system as the 5196 reference: matching background atmosphere, header/title construction, open side analytics, translucent KPI treatment, chart styling, central visual emphasis, and floating capsule navigation. Business structure and backend-derived numbers remain unchanged.
