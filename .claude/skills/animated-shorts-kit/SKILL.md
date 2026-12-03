---
name: animated-shorts-kit
description: Make viral-style 2D-character / 3D-world animated story shorts (YouTube Shorts, TikTok, Reels) with Claude, Three.js and Remotion. Use when someone wants to plan, script, build, check or improve an animated short — story formula, 20 ready characters, grocery-store and 1930s-downtown sets, camera rules, agent team, logic/framing checkers and a version workflow.
---

# Animated Shorts Kit

A starter kit from a real 2-video project (a 1930s shopping-cart story and a parking-meter story).
It gets you to roughly 80% of a finished short on day one; your own taste and the last round of fixes do the rest.

## What is inside
| Folder | What | Read it when |
|---|---|---|
| `references/01_WORKFLOW.md` | The 4-step method + versions, render, checks | Always first |
| `references/02_STORY_FORMULA.md` | Hook, story arc, details, ending, captions, sound | Writing the script |
| `references/03_CAMERA_GRAMMAR.md` | Measured camera rules (push-ins, travel instead of cutting, framing) | Planning shots |
| `references/04_SHAPE_GUIDE.md` | Character shapes, proportions, line weight | Building/editing characters |
| `references/05_AGENT_TEAM.md` | Ready prompts for the agent team, the director and the judge | Improving a version |
| `references/06_CHECKS.md` | Logic + framing checklists and hard gates | Before every render |
| `references/07_BASIC_LIGHT.md` | Simple light rules | Lighting a scene |
| `references/08_PREMIUM_LIGHT.md` | Premium light: the measure → compare → prompt method, the two light tiers (Lite / Full) and every prompt we used | Making it look premium (always, after v1) |
| `library/characters/` | 20 characters (JSON + description) | Casting |
| `library/environments/` | Grocery store, workshop, downtown street, cars, props, base palette | Building the set |
| `code/` | A working mini studio (tested): characters/rig, sets, camera, checkers, premium render with two light tiers (Lite / Full), `render.command` | Building the video — read `code/CODE_README.md` |

## How to work with the user
1. Ask what the story is (or help pick one). Fact-check it, and check nobody has already made the same short.
2. Write the script with `02_STORY_FORMULA.md` (45–65 s, one-sentence hook, no year/"once upon a time" opening).
3. Plan shots with `03_CAMERA_GRAMMAR.md`. Reuse what the kit already has as much as possible: cast from the 20 characters in `library/characters`, build sets from `library/environments` and the code kits (grocery store, 1930s downtown street, cars, parking meters, props). Only build something new when the story really goes somewhere the kit doesn't cover — and build it in the same style.
4. Build with `code/` (see `code/CODE_README.md`): copy `src/videos/01_example`, edit timeline/stage/takes/set. Missing pieces: write them in the same style (flat toon materials, dark ink outlines, white ball heads).
5. Run the checks in `06_CHECKS.md` with code, not by eye. Ask the user where to render: on their own computer (recommended — much faster: `render.command`) or in your cloud sandbox (slow; previews and stills only). Ask which light: Lite, Full, or both to compare (`08_PREMIUM_LIGHT.md`).
6. Watch the WHOLE preview (contact sheets every ~0.5 s), fix, and keep every version (v1, v2, v3…) in an archive.
7. The user is the final judge: an agent checks everything word for word; cartoon magic (a chair becoming a cart) is fine.

## Light
Version 2 of this kit includes the premium light from our second video: two tiers, **Lite** (premium light + colour) and **Full** (Lite + sun-following face shading + brush line weight). Recommend trying both on the first preview. After v1, use the method in `08_PREMIUM_LIGHT.md`: measure against the reference, fix the biggest difference, measure again.
