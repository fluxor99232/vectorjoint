# VectorJoint logo kit: Dovetail Seam

Two parts locked by rounded edge-to-edge dovetails. The white seam is a real gap (transparent), not a stroke, so it works on any background.

## Files

| File | Use |
|---|---|
| `svg/vectorjoint-mark.svg` | Mark for light backgrounds (navy + orange) |
| `svg/vectorjoint-mark-on-dark.svg` | Mark for dark backgrounds (cream + orange) |
| `svg/vectorjoint-mark-mono.svg` | One colour, uses `currentColor` (set it with CSS `color`) |
| `svg/vectorjoint-lockup.svg` / `-on-dark.svg` | Mark + wordmark; the text is converted to outlines, so no font is needed |
| `svg/vectorjoint-app-icon-1024.svg` | App icon master on Apple's 1024 grid (824 px artwork) |
| `png/` | PNG copies of the marks and lockups |
| `AppIcon.appiconset/` | Drop into `Assets.xcassets` in Xcode (all macOS sizes from 16 to 1024 px) |

## Colours

| Name | Hex | Role |
|---|---|---|
| Navy | `#17213B` | Ink, dark backgrounds |
| Laser orange | `#FF5A1F` | Accent, right-hand part |
| Cream | `#F3ECDD` | Ink on dark, light backgrounds |

## Wordmark

"Vector" in Space Grotesk Medium (500), "Joint" in Space Grotesk Bold (700), letter-spacing −0.02em, one word, no space. Space Grotesk is free under the SIL Open Font License (Google Fonts).

## Rules

- Clear space: keep at least ¼ of the mark's width empty on every side.
- Minimum size: 16 px for the mark, 96 px wide for the lockup.
- Don't recolour the two parts, swap their sides, rotate the mark or fill the seam.
