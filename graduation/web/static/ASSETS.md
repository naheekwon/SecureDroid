# SecureDroid assets

## Inside Android overview artwork

- File: `android-overview-head-v1.png`, 1254 × 1254, added 2026-11-03.
- Created with the built-in `image_gen` tool from the user's Inside Android
  close-up mockup (composition) and `securedroid-hero.png` (material reference).
- A separate head-only illustration with dark textured metal, silver highlights,
  two black eyes and antennae. No text or data is embedded in the artwork.
- Used only in Overview; the full-body hero and its pointer effects are unchanged.
- Desktop: right-aligned, natural aspect ratio, lower edge masked into black.
  Mobile: below the text, with reserved square space. No whole-image blur.
- Original generated PNG is stored locally and lazy loaded; no external image
  request is made at runtime.

## API Communities globe

- File: `api-community-globe-v1.png`, 1254 × 1254, added 2026-11-03.
- Created with the built-in `image_gen` tool using the user's Earth image as a
  visual reference and homepage screenshot as the placement/style reference.
- Displayed beneath the API Communities introduction. The silver network is
  illustrative artwork, not a geographic projection of the saved API dataset.
- The interactive API graph and its actual data remain separate and unchanged.
- Original generated PNG copied into this directory; no external asset request
  is needed at runtime. The image is lazy loaded with its dimensions reserved.
- The original has residual light at its left rectangular edge. Two CSS radial
  alpha masks combine an opaque globe silhouette with a wider elliptical falloff
  around the sun bloom. This replaces the narrow linear edge fade so the outer
  light disappears along a curve rather than a visible vertical strip. The
  globe and its bright atmospheric rim stay opaque. The PNG, displayed dimensions
  and placement are unchanged; no blur or border radius is applied.

Generation prompt:

```text
Use case: stylized-concept. Asset type: a single finished square website illustration, not a website screenshot. Reference image 1 is the user's dark Earth photograph: match its composition, realism, land/cloud textures, grayscale palette, upper-left silver sunrise, and predominantly night-side sphere very closely. Reference image 2 shows the SecureDroid black website where this asset will be placed under the API Communities text; do not reproduce any UI or text. Create a beautiful cinematic realistic dark Earth seen from space, Asia and the Pacific facing the viewer, full round globe filling about 88% of the square, slight right offset. Upper left edge has a very fine crisp icy-white atmospheric rim and a soft white sun flare just outside it; left hemisphere has detailed charcoal continents and wispy textured clouds, right hemisphere fades into near black. Replace city lights with an intricate but restrained constellation of API-style network nodes on the visible Earth surface: small silver/cool-white pinpoints with varied brightness and size, a few delicate glowing central nodes, many extremely thin smooth pale connecting arcs following the curvature of the planet, grouped into organic connected clusters especially around East Asia, Southeast Asia and the northern Pacific. It must look like SecureDroid's refined white-on-black node graph conforming to the globe, not a wireframe globe, not neon cybersecurity. Do not draw latitude-longitude grids. No huge bright circles, hexagons, labels, arrows, logos, text or UI elements. Keep the planet photographic and three dimensional; the network is fine and secondary to the recognizable Earth, but readable at 350px square. Deep pure black #000 background reaching the edges, tiny sparse silver stars only, no wide gray rectangular backdrop, no colored blue/purple/orange glow, no lens flare streaks. Keep a little black breathing space below the planet and fade all ambient glow to black before the outer square edges. Premium monochrome, sharp fine detail, subtle silver highlights, not flat vector graphics. Generate this final artwork only.
```

## Hero artwork

Current version (2026-10-09): the original `securedroid-hero.png` with subtle
cursor-reactive lighting and subtle 2D hover/parallax. A masked, brightened duplicate
of the unchanged image follows the pointer only over the mascot. This is a 2D
compositing effect, not physically based relighting. The poster and light share
one transform (up to 20px/14px translation and 0.8 degrees tilt); text stays fixed.
The 3D script, generated surface map, Three.js and control icons below are
preserved as unused experiment files; the homepage does not load them. At the
user's request the hover effects are automatic, with no control or saved choice.
They remain active under reduced motion on mouse devices; unrelated page
transitions retain their reduced-motion handling. No OS settings are changed.

## Unused 3D Experiment

- `hero-3d.js` builds actual mesh geometry with Three.js: hemisphere, bevelled
  lathe torso, capsule limbs and antennae, circular eyes with metal rims.
- This procedural model is newly authored for the site, not reconstructed from
  the supplied image and not an imported Android/Google model asset.
- The material uses a generated worn-surface map, neutral black/gray materials,
  and a black studio environment with narrow white softbox reflections.
- Three.js is pinned to 0.180.0, with core/module builds and `RoomEnvironment.js`
  vendored locally from https://cdn.jsdelivr.net/npm/three@0.180.0/.
- [Official source](https://github.com/mrdoob/three.js/tree/r180),
  [documentation](https://threejs.org/docs/),
  [MIT license](vendor/three-0.180.0/LICENSE).
- Added 2026-10-09. The image below was the experiment's loading/WebGL fallback;
  it is now the active hero again.

## Unused Surface Revision

- File: `droid-surface-height-v1.png`, 1254 x 1254, added 2026-10-09.
- Tool: built-in image generation, using `securedroid-hero.png` only as a material-style reference.
- Used for shallow bump, roughness variation and subtle grayscale color variation.
  This is an artistic approximation, not measured PBR data or recovered original material maps.
- Torso and capsule UVs use physical height to prevent stretched surface patterns;
  limbs use a separate repeat scale. The original fallback image is unchanged.
- Studio panels replace the previous general room environment. `RoomEnvironment.js`
  remains in the pinned vendor directory but is no longer imported.

Generation prompt:

```text
Use case: style-transfer. Asset type: seamless grayscale bump/height texture for a Three.js 3D material.
The supplied image is a MATERIAL STYLE REFERENCE ONLY: study the black Android mascot's finely cracked,
worn obsidian-like lacquered metal surface. Create ONE square 1024x1024 tileable orthographic surface
height map covering the ENTIRE image, no robot or object silhouette. Dense natural irregular fine
craquelure and chipped coating: smooth broad irregular islands separated by very narrow shallow
recessed dark fissures, gently worn rounded edges, subtle fine scratches and tiny pits. Around 20-35
irregular islands across the image width; vary sizes and density naturally, avoid a uniform cellular
grid. Grayscale only: a medium-light gray surface (roughly 150-190 on 0-255), darker fine recesses
(roughly 70-115), slightly lighter gently raised worn edges. Height variations are shallow, NOT chunky
boulders or deep pavement cracks. Smooth flat island interiors with subtle fine grain. This is a HEIGHT
MAP, not a color photograph: no baked directional lighting, no cast shadows, no specular hotspots,
no gradient, no perspective, no vignette, no text, no logos, no robot, no framing. Seamless repeat across
opposite edges. The desired final rendered material will be glossy black worn metal with silver grazing
highlights; do not bake that lighting into this grayscale map.
```

The requested dimensions were 1024 x 1024; the tool returned 1254 x 1254 and the
original returned file is used without resampling. Seamless tiling was requested,
not mathematically guaranteed by the generator.

## Active Hero Image

- File: `securedroid-hero.png`, 1672 x 941.
- Source: the user's attached SecureDroid reference screenshot.
- Tool: built-in image generation, reference-guided edit, 2026-10-08.
- Text and controls are HTML; they are not baked into the generated image.
- This is project artwork, not a claim of Android/Google endorsement.

Generation prompt:

```text
Use case: precise-object-edit. Asset type: background image for a real Flask website.
Edit target: the last attached SecureDroid website screenshot. Remove ALL text,
letters, navigation, buttons, logos made of text, horizontal divider lines, footer
and UI. Reconstruct the underlying Android robot body where the large SecureDroid
word covers it. Keep the single front-facing black metallic Android mascot, the
same pose, exact proportional round head with two antennas and round dark eyes,
rounded torso, vertical arms and two short legs. Preserve its worn glossy black
stone-metal texture and white/silver rim lighting, black-on-black studio background.
Keep the full robot centered, occupying approximately 65 percent of image height
and 29 percent of image width, with spacious perfectly near-black background
extending to all four edges. Same reference composition, monochrome premium
photorealistic 3D-render look, straight-on view. 16:9 wide image. No new subjects,
no text of any kind, no typography, no symbols, no UI, no colored glow, no decorative
circles. The robot must be completely visible from antenna tips to feet.
Background stays opaque black.
```

## Icons

- `android.svg`: Google Material Icons, retrieved 2026-10-09. Unmodified source;
  rendered as a white CSS mask beside the workspace wordmark.
- Source: https://raw.githubusercontent.com/google/material-design-icons/master/src/action/android/materialicons/24px.svg
- License: [MATERIAL-ICONS-LICENSE](MATERIAL-ICONS-LICENSE), Apache 2.0.

- `arrow-right.svg`, `rotate-ccw.svg`, `play.svg`, `pause.svg`: Lucide Static 0.468.0, ISC license.
- Source: https://cdn.jsdelivr.net/npm/lucide-static@0.468.0/icons/arrow-right.svg
- License: [LUCIDE-LICENSE](LUCIDE-LICENSE).

## Fonts

All pages use shared local Google Fonts Latin WOFF2 distributions in `vendor/fonts/`:

- Inter 600 for page/section headings; 700 for the workspace wordmark. Homepage
  section headings and workspace page titles use `-.015em` letter spacing;
  Korean result titles retain their existing spacing and weight.
- Public Sans 400–500 for navigation and English body text.
- DM Mono 400–500 for existing graph counts, small labels, API labels, tooltips,
  and code/signatures. Numerical results retain tabular figures.
- These unmodified files total 105,448 bytes. Source URLs, CDN versions, SHA-256
  checksums, retrieval date, and independently pinned license commit are recorded
  in [sources.json](vendor/fonts/sources.json).
- SIL Open Font License 1.1 notices: [Inter](vendor/fonts/inter-OFL.txt),
  [Public Sans](vendor/fonts/publicsans-OFL.txt), [DM Mono](vendor/fonts/dmmono-OFL.txt).

`site-fonts.css` is loaded once by `base.html`; navigation and heading fonts are
preloaded locally, with `font-display: swap`. There are no runtime font CDN requests.
The central `SecureDroid` hero title remains Arial/Helvetica 700 with its original
size and spacing. Analysis, evidence, rule-management, and error pages share the
same typography roles. Korean text continues to use the same local Noto Sans KR subset.
System-font metrics can differ by host platform.

`securedroid-korean.woff2` is a local Korean subset of Noto Sans KR, converted
from the variable TTF with fontTools `pyftsubset`. It supplies Hangul characters
on machines without Korean fonts. Font-family alias: `SecureDroid Korean`.

- Source: https://github.com/google/fonts/tree/main/ofl/notosanskr
- Source file: `NotoSansKR[wght].ttf`, downloaded 2026-10-08.
- Subset: U+0020-00FF, U+1100-11FF, U+3130-318F, U+AC00-D7AF.
- License: SIL Open Font License 1.1, [NOTO-OFL.txt](NOTO-OFL.txt).

## API Community Graph

- `api-community-preview.json` is a derived archive excerpt produced by
  `python3 -m graduation.export_graph_preview`. It combines exact API signatures
  from `xai_sample_reports.jsonl` with node/edge data decoded from the 30 existing
  `graphs/sample_*_influence_graph.html` Plotly files. JavaScript in those files is
  never executed. Original research files are not changed.
- Current excerpt: 248 nodes, 893 unique undirected edges, 41 original community
  IDs. Source filenames and SHA-256 hashes are included. No PPMI weight,
  modularity, security label or risk score is invented. This is not the full
  reference graph and absent edges are not evidence of no relationship.
- `community-graph.js` renders the excerpt with Canvas 2D. Coordinates, point
  brightness and slow ambient movement are presentation choices only. D3 lays
  out the existing edges; it does not detect communities or run research models.
  The revised layout uses irregular, diagonally staggered clouds and 2D depth
  layers. Node prominence uses degree relative to local/global maxima in this excerpt, with
  additional depth and selection styling. It is not full-graph centrality or XAI
  attribution. Curved paths preserve their endpoints; no decorative data edges or
  extra API nodes are added. Cached Canvas light sprites combine an offset
  white core, continuous optical falloff and fine rays on a few hub nodes. They
  replace solid disks and concentric selection rings; they do not represent a
  physical 3D model. Persistent bloom uses the top 24% of each community's degree
  ranking, excluding isolated nodes; other nodes use a compact cool-white core.
  Hover smoothly highlights the point and its actual neighbors without switching ambient lighting. A separate leader connects the
  selected API to its tooltip, not to another API.
- `.graph-atmosphere` is an `aria-hidden`, pointer-inert Canvas behind the data.
  Each light field accumulates broad kernels at actual API positions and modulates
  that density with domain-warped multiscale noise and transparent breaks.
  Communities with at least four displayed nodes get a cached density atlas. Rendered
  centers and spreads track the sqrt(degree + 1)-weighted moments of actual pixel positions
  each frame. Haze has a decorative base intensity, with relative degree sums adjusting
  emphasis rather than suppressing sparse groups. The dense C4 field is attenuated to
  15% with its broad diffusion pass omitted for legibility; node glow is unchanged.
  Upper-right C1 retains its wisps and diffusion pass at 55% intensity. Lower-left
  C17 preserves texture alpha up to 18/255, with a smooth compression above that
  threshold to soften only dense patches. C63/C0 are unchanged.
  This is not evidence of risk or additional edges.
  Off-data corner wisps have been removed. The primary field breathes with an 18-second
  period and 5.5% amplitude; secondary fields use 26 seconds and 1.5%. Motion reduction
  disables breathing and transitions. This is 2D compositing, not physical volumetrics.
  Up to 36 subpixel dust marks (14 in narrow fields) are decorative only, never
  clickable nodes or counted evidence. No external imagery or new data was added.
  Density textures are generated once; the ground is cached by display size, while
  light-field composition follows live cluster coordinates.
- D3 7.9.0 is vendored from https://cdn.jsdelivr.net/npm/d3@7.9.0/dist/d3.min.js.
  [Official force-layout documentation](https://d3js.org/d3-force/simulation).
  License: [ISC](vendor/d3-7.9.0/LICENSE).
- `network.svg`, `orbit.svg`, `shield-check.svg`, `mouse-pointer-2.svg` are
  unmodified Lucide Static 0.468.0 icons from jsDelivr, using the existing
  [ISC license](LUCIDE-LICENSE).
