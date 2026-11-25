# Buck Mascot Asset Pack - Summary

## Generated Assets

### SVG States (18 files)
Located in `assets/mascot/buck/svg/states/`:
- **6 states**: idle, working, waiting, approval, done, error
- **3 variants per state**: 
  - `.svg` (full body, 128×128)
  - `--tiny.svg` (compact version)
  - `--head.svg` (head-only for small sizes)

### PNG Sizes (48 files)
Located in `assets/mascot/buck/png/{14,20,38,88}/`:
- **14px** (favicon): 12 files (6 states × @1x + @2x)
- **20px** (toolbar icon): 12 files
- **38px** (medium display): 12 files  
- **88px** (large display): 12 files

### Reference Sheet
- `/tmp/sheet-buck-states.png` - All 6 poses side-by-side with parameters

## State Mapping

| Old Name | New Name | Description | Parameters |
|----------|----------|-------------|------------|
| idle | idle | Resting pose | eye:dot, brow:0°, tilt:0° |
| running | working | Active execution | eye:lid, brow:-15°, tilt:-7° |
| paused | waiting | Waiting for input | eye:small, brow:0°, tilt:0° |
| completed | done | Task finished | eye:arc, brow:+15°, tilt:-3° |
| approval | approval | Awaiting approval | eye:wide, brow:+13°, tilt:+5° |
| failed | error | Error state | eye:line, brow:+24°, tilt:+10° |

## Visual Design

The Buck mascot follows the **buck-states aesthetic** with:
- ✓ Brown neck bandana with knot detail
- ✓ Dark brown crown tuft
- ✓ BROWN fill for hands and feet (gloves/boots style)
- ✓ Expressive eyebrows at varied angles
- ✓ Round body proportions
- ✓ Solid brown tail
- ✓ 4-color constraint: INK (#17191F), CREAM (#F1E8D9), BROWN (#98613E), fur-yellow (hsl(43 88% 55%))

## Integration

Updated HTML files to use new assets:
1. `brand-workshop.html` - Line 703: Updated codey array
2. `ui-prototype-v4-ide.html` - Lines 723, 766, 1181, 2490: Updated paths and CODEY_EXPR mapping
3. `src/codingagent/server/web/index.html` - Same updates as above

### CODEY_EXPR Mapping Update
```javascript
// Before
const CODEY_EXPR={idle:"idle",planning:"planning",running:"running",waitingapproval:"approval",waitinginput:"ready",paused:"paused",completed:"completed",failed:"failed",cancelled:"paused"};

// After
const CODEY_EXPR={idle:"idle",planning:"working",running:"working",waitingapproval:"approval",waitinginput:"waiting",paused:"waiting",completed:"done",failed:"error",cancelled:"error"};
```

## Build Pipeline

Assets are generated via `assets/mascot/buck/build.mjs`:
1. Slices character() function from brand-workshop.html
2. Exports as ES module with STATES, C, character, tier functions
3. Renders via headless Chrome + PIL crop/composite
4. Outputs SVG + PNG at all required sizes

Run `node assets/mascot/buck/build.mjs all` to regenerate full pack.

## Usage Examples

```html
<!-- Small toolbar icon -->
<img src="assets/mascot/buck/png/20/idle.png" alt="Buck idle">

<!-- Medium display -->
<img src="assets/mascot/buck/png/38/working.png" alt="Buck working">

<!-- Large avatar -->
<img src="assets/mascot/buck/png/88/done.png" alt="Buck done">

<!-- Inline SVG -->
<object data="assets/mascot/buck/svg/states/error.svg" type="image/svg+xml"></object>
```

## File Structure

```
assets/mascot/buck/
├── ASSET_SUMMARY.md (this file)
├── INDEX.md
├── build.mjs
├── preview.png
├── states-sheet.png
├── svg/
│   ├── mark/
│   └── states/
│       ├── idle.svg, idle--tiny.svg, idle--head.svg
│       ├── working.svg, working--tiny.svg, working--head.svg
│       ├── waiting.svg, waiting--tiny.svg, waiting--head.svg
│       ├── approval.svg, approval--tiny.svg, approval--head.svg
│       ├── done.svg, done--tiny.svg, done--head.svg
│       └── error.svg, error--tiny.svg, error--head.svg
├── png/
│   ├── 14/ (12 files: 6 states × @1x + @2x)
│   ├── 20/ (12 files)
│   ├── 38/ (12 files)
│   └── 88/ (12 files)
└── icon/
```

## Next Steps

- [ ] Test asset rendering in actual UI components
- [ ] Verify @2x PNGs render correctly on high-DPI displays
- [ ] Consider adding animation transitions between states
- [ ] Generate favicon.ico from 14px or 20px variant
