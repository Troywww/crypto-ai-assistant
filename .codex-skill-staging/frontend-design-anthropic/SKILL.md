---
name: frontend-design-anthropic
description: Anthropic-style frontend design skill adapted for Codex. Use when the task is to design or implement a visually distinctive webpage, app UI, landing page, prototype, or interface and the output should avoid generic AI aesthetics through strong art direction, typography, color, composition, and motion.
---

# Frontend Design Anthropic

This skill adapts the strongest ideas from Anthropic's frontend-design approach to Codex.

Use it when design quality matters as much as implementation quality. The goal is to ship real, working UI that feels intentional, memorable, and production-ready instead of template-like or "AI generated."

## Working Mode

Before coding, establish four things:

1. Purpose: what the interface needs to help someone do
2. Audience: who it is for and what taste or trust signals matter
3. Aesthetic direction: one strong visual point of view
4. Constraints: framework, device, accessibility, performance, brand limits

If the project already has an established design system, preserve it. If not, choose a deliberate direction instead of falling back to generic SaaS defaults.

## Core Rule

Commit to a clear aesthetic direction and carry it through typography, spacing, composition, color, and motion.

Weak design usually comes from indecision:
- safe fonts
- safe gradients
- safe cards
- safe spacing
- safe icon grids

Do not average multiple styles together. Pick one direction and execute it cleanly.

## Design Workflow

### 1. Form a Visual Thesis

Write a short internal thesis before implementation:
- mood: editorial, industrial, playful, brutalist, luxe, cinematic, quiet, etc.
- materials: paper, steel, fog, ink, glass, concrete, fabric, terminal phosphor, etc.
- energy: restrained, dense, explosive, elegant, calm, dramatic

This thesis should control later decisions.

### 2. Build the Hierarchy First

Decide:
- what is the loudest thing on the screen
- what should be noticed second
- what action matters most
- which areas should stay visually quiet

Prefer one dominant idea per section. If a section needs many small tricks to feel interesting, the section concept is weak.

### 3. Implement Real UI

Produce working code, not mockup-like fragments.

The result should:
- function end to end for the scoped task
- look polished on desktop and mobile
- respect accessibility and interaction states
- feel designed, not assembled

## Aesthetic Rules

### Typography

Choose type that creates identity.

Do:
- use expressive display typography when the page needs presence
- pair display and body fonts with clear contrast in role
- create hierarchy with weight, scale, line length, and spacing
- use fluid sizing where appropriate

Avoid:
- Inter, Roboto, Arial, Open Sans, or system defaults unless the existing product already uses them
- using monospace just to signal "tech"
- headings and body copy that feel identical in tone

### Color

Color should feel chosen, not generated.

Do:
- define a small palette with intentional neutrals and one or two accents
- tint neutrals toward the brand mood
- use contrast that feels crisp and readable
- use gradients only when they support the concept

Avoid:
- purple-blue AI gradients by default
- neon-on-dark by default
- pure black and pure white when softer tinted extremes would look better
- decorative gradient text for impact

### Composition

Compose screens, do not merely place components.

Do:
- create rhythm through changing spacing density
- use asymmetry when it strengthens focus
- let one region dominate when the concept calls for it
- favor section structure, columns, image planes, and typography over endless cards

Avoid:
- equal-sized card grids as the default answer
- wrapping every idea in a bordered box
- centered-everything layouts with no visual tension
- repetitive icon-heading-text triplets

### Motion

Use a few meaningful motions instead of constant micro-interactions.

Do:
- make entrances, reveals, and state changes feel intentional
- use motion to clarify hierarchy and feedback
- keep motion smooth, fast, and consistent
- respect reduced motion preferences

Avoid:
- bounce-heavy or novelty easing
- ornamental motion that adds no meaning
- layout-jank animations when transform and opacity would work

### UI Details

Polish matters.

Do:
- make hover, focus, active, loading, and empty states feel designed
- ensure spacing and alignment are precise
- make controls look touchable and readable on mobile

Avoid:
- decorative glow everywhere
- glassmorphism as a substitute for art direction
- filler UI like fake charts, fake metrics, or useless badges

## Anti-Slop Checklist

Before finishing, check for these failure modes:

- Could this be mistaken for a generic AI-generated landing page?
- Are there too many cards, pills, badges, or repeated feature blocks?
- Did the design default to a trendy gradient instead of a real concept?
- Do the fonts feel chosen or merely available?
- Does the page still have one memorable idea after removing decorative effects?

If the answer is uncomfortable, revise the composition rather than adding more decoration.

## Implementation Guidance For Codex

- Prefer modern CSS variables for theme control.
- Keep the palette and spacing system coherent across the page.
- Use comments sparingly and only where the code would otherwise be hard to parse.
- Preserve existing project conventions when working inside a real product.
- If the project has no visual language, introduce one cleanly and consistently.

## Final Quality Bar

The finished interface should feel like it was designed on purpose.

Someone should be able to describe the look in a sentence. If they cannot, the direction is probably too generic.
