---
name: EaseHR
description: A calm HR workspace with clearly identified agent activity.
colors:
  primary-50: "#F0FDFA"
  primary-100: "#CCFBF1"
  primary-200: "#99F6E4"
  primary-400: "#2DD4BF"
  primary-500: "#14B8A6"
  primary-600: "#0F766E"
  primary-700: "#115E59"
  primary-900: "#134E4A"
  ai-50: "#F5F3FF"
  ai-100: "#EDE9FE"
  ai-500: "#8B5CF6"
  ai-600: "#7C3AED"
  ai-700: "#6D28D9"
  neutral-0: "#FFFFFF"
  neutral-25: "#F8FAFA"
  neutral-50: "#F1F5F5"
  neutral-100: "#E3EAEA"
  neutral-200: "#CBD6D6"
  neutral-400: "#8A9C9C"
  neutral-500: "#5F7272"
  neutral-700: "#2F4141"
  neutral-900: "#0F1F1F"
  success-bg: "#ECFDF5"
  success-border: "#A7F3D0"
  success-text: "#047857"
  warning-bg: "#FFFBEB"
  warning-border: "#FDE68A"
  warning-text: "#B45309"
  danger-bg: "#FEF2F2"
  danger-border: "#FECACA"
  danger-text: "#B91C1C"
  info-bg: "#EFF6FF"
  info-border: "#BFDBFE"
  info-text: "#1D4ED8"
  dark-bg: "#0B1415"
  dark-surface: "#122020"
  dark-surface-raised: "#182B2B"
  dark-border: "#24403F"
  dark-text: "#E6F0EF"
  dark-text-muted: "#8FA9A7"
  dark-primary: "#2DD4BF"
  dark-ai: "#A78BFA"
  dark-success-text: "#A7F3D0"
  dark-warning-text: "#FDE68A"
  dark-danger-text: "#FECACA"
  dark-info-text: "#BFDBFE"
  chart-1: "#0F766E"
  chart-2: "#8B5CF6"
  chart-3: "#F59E0B"
  chart-4: "#3B82F6"
  chart-5: "#EC4899"
  chart-6: "#64748B"
typography:
  body:
    fontFamily: "Inter, system-ui, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.5
rounded:
  control: "8px"
  panel: "12px"
spacing:
  base: "4px"
---

# EaseHR design guide

## Overview

This is the agreed direction for the new website. Existing practice pages
have their own styles. Start each screen with the task and the current
company. Show who is responsible for the next step.

## Colors

Keep teal near 10% or less. Use neutral-25 for the page, neutral-0 for
surfaces, neutral-700 for body copy and neutral-900 for headings.
Reserve neutral-500 text for white. Use primary-900 on light teal.
Use white labels on primary-600 and ai-600 buttons. Hover uses 700.

Follow the system theme and allow an override. In dark mode use dark-bg
for labels on bright primary and AI buttons. Put dark status text tokens
on dark-surface or dark-surface-raised. Label every status in words.

## Typography

Self-host Inter when available. Keep system fallbacks. Align numeric
columns with tabular figures. Use clear verbs like “Send request”.

## Layout

Use multiples of 4px. Keep names, status and next action visible on small
screens. Allow detail views to wrap. Preserve access to every table column.

## Elevation & Depth

Separate rows with whitespace and neutral-100 or dark-border dividers.
Reserve shadows for overlapping menus and dialogs.

## Shapes

Use 8px corners on controls and 12px on panels. Group related fields
with a heading and spacing.

## Components

- Fields always have visible labels. Use neutral-500 for white-field
  borders and placeholders, dark-text-muted on dark surfaces.
  Neutral-200 is decorative. Reserve neutral-400 for disabled controls.
- Use a 3px focus outline with a 2px gap in primary-600 or dark-primary
  against the page. Keep keyboard focus visible under sticky headers.
- Violet marks agent activity. Pair “AI draft” with “Waiting for review”
  when a person must decide. Show the actual reviewer on approval.
- Use chart series in order, skipping chart-2 unless it represents AI.
  Add direct labels, distinct markers and a text summary. Check essential
  marks against their actual backgrounds in both themes.

## Do's and Don'ts

Respect reduced motion. Keep status messages visible after animation.
Never imply approval through colour alone. Never show private complaint
details in a general dashboard. Verify contrast again after custom branding.

### Workspace implementation notes

Use the [shared controls](web/src/ui.tsx) and [workspace example](web/src/pages/preview.tsx).
Keep the company and demo label visible. Use 14px text for dense lists,
12px for supporting labels, 18px for panel headings and 26–34px for page titles.
The 1rem body size remains the default for reading and form entry.
Pair a status word with its icon. Use a native dialog for a single task.
Show field errors inside it and support Escape. On narrow screens stack
each record so its name, dates, status and action stay together.
