# itemkit punch list

Started 2026-12-24. A portable editor for 7.62 items, mercs, models and (if possible) maps, for every
7.62 game and mod. Nothing here is proven until it says "seen in game".

## Editor (first)
- [x] Read items from every install: Hard Life, GEG Redux, Blue Sun, HWM, Mercapocalypse
- [x] One page per item: picture, stats, ammo, magazines, attachments, shops, which files it comes from
- [x] Edit and save as separate override files, with install and undo (names and stats seen in game, both games)
- [x] Copy an existing item as a new one (not yet seen in game)
- [x] Mercs: stats, skills, gear, portrait (not yet seen in game)
- [ ] Mercs: hire price, adding a new one (needs compiled quest script work)
- [x] Portable: unzip and double-click, Python included
- [ ] Shop stock and a copied item bought in a new game, seen in game

## 3D models
- [x] Read the game's model format and preview it in the browser
- [x] Export to a common format (OBJ), so Blender can open it
- [x] Import a new or changed model (passes self-test)
- [ ] An imported model seen in game
- [x] Guided picture-to-model: photo rules, drives ComfyUI, or takes a .glb from any site
- [ ] Try it with a real photograph
- [ ] Let the user place attach points (muzzle, scope, magazine) on a new model

## Maps (the long shot)
- [x] Which files make up a map
- [x] Terrain, buildings and objects: read and show a top-down view
- [x] Pathfinding data: read (MARKS.CP, a precomputed visibility graph)
- [x] Move named places (not yet seen in game)
- [ ] Find whether a mod can override Media.pack files (try on a copy of the game)
- [ ] Move or add an object, rebuild collision and nearby path links
- [ ] Make a new map (start from a renamed copy of an existing level)

## Rules
Self-contained and dependency free. Only bundle what its licence allows. No game files in the repo.
Back up saves before running the game and remove test changes afterwards. Nothing is pushed without asking.
