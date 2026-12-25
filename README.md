# itemkit: an item editor for 7.62

See and change the weapons, magazines, ammunition, attachments, armour, shops and characters of
**7.62 High Calibre** (including Blue Sun, HWM and Mercapocalypse) and **7.62 Hard Life** (including mods
such as GEG), in your web browser. Nothing to install.

## Start

1. Unzip the whole folder anywhere.
2. Double-click `itemkit.bat`. A page opens in your browser. Keep the black window open while you work.
3. Press **Game…** and pick your game folder. The ticked mods or archives decide whose files you see.

It only listens on your own computer, and it sends nothing anywhere.

## What you can do

| | |
|---|---|
| **Items** | Every weapon, magazine, box, round, grenade, mine, armour, attachment and key, with picture, 3D model, stats, price, sounds, compatible attachments and magazines, the shops that sell it, and which files it all comes from |
| **Change** | Stats, name, description, price; copy an item as a new one; put it in a shop or crate; compare two |
| **Models** | Turn the model in the browser, download it as OBJ for Blender, bring a new one back, replace the icon |
| **From a photo** | With [ComfyUI](https://comfy.org) on your PC, choose a photo and press Generate; you never touch its node graph. Or load a `.glb` from any image-to-3D site |
| **People** | Skills, details and carried gear of existing characters |
| **Maps** | Any level from above, its walking points, and its named places, which you can move |

## A quick tour

### Pick your game

![Choosing the game](docs/game.png)

1. Installs found on your PC. You can also type a folder or press **Browse…**.
2. The archives or mods to load. What you tick decides whose items you see.
3. **Open**.

### An item

![A weapon page](docs/item.png)

1. Change game or mods at any time.
2. The kind of item: weapons, magazines, ammunition, attachments, armour and more. Search and filter under it.
3. The name shown in the game. Type over it to rename.
4. Save, copy as a new item, put in a shop, or compare two.
5. The game's own 3D model. Drag to turn it.
6. Download the model, replace it, or make one from a photo.
7. Nothing reaches the game until you press this.

### Its stats and what fits it

![Stats, description, magazines and ammunition](docs/stats.png)

1. Every value from the game's files. Changed boxes turn gold until you save.
2. The names are the game files' own names.
3. The description shown in the game.
4. Magazines that fit. Click one to open it.
5. Ammunition it can fire.

### A character

![A character page](docs/person.png)

1. Save your changes to this person.
2. Skills.
3. Many soldiers share one gear list; the page says so, because a swap changes it for all of them.
4. Gear depends on how far the game has got. Stages with the same gear share a button.
5. Each item is listed once, sorted by kind, with how many of the possible loadouts include it. Type another
   item ID to swap it in every loadout of those stages.

A character with one fixed kit shows a single list with counts such as ×4. After following a link to an item,
**Back** returns you to the character you were on.

### A map

![Blue Sun Base from above](docs/maps.png)

1. Pick a level.
2. Show the walking points the game uses to find paths, and save places you moved.
3. Each dot is a named place. Click one, then click where it should go.
4. The same places as a list.

### A model from a photo

![The photo dialog](docs/photo.png)

1. How to take the photo. This matters more than anything else.
2. One-time setup, shown only until ComfyUI is found.
3. Choose your photo and press **Generate**.
4. No suitable graphics card? Load a `.glb` from any image-to-3D site.

### Your changes

![The list of changed files](docs/changes.png)

Every file you have changed, whether it is in the game yet, and a way to undo each one.

## Your game stays safe

Your changes live in itemkit's `work` folder until you press **Put my changes into the game**.
**My changes** lists them and takes them out again.

- **Hard Life:** they go in as a mod of their own, `Mods\itemkit`, loaded last. When you load an older save
  the game says the mod list does not match. Answer **Yes**.
- **7.62 High Calibre:** they go in as loose files, which the game reads instead of its archives. A loose
  file that was already there is backed up and put back on removal.

Copy your `Saves` folder first anyway. The game autosaves when you enter a location.

## What has and has not been tried

| | |
|---|---|
| Changed names and stats showing in the game | **Seen in game**, both Hard Life (with GEG) and the older game (with Mercapocalypse and Blue Sun) |
| Every editing path, on both games' real files | Passes `tests/selftest.py` |
| New shop stock, copied items, edited characters in game | **Not yet seen in game** |
| New 3D models, new icons, moved map places in game | **Not yet seen in game** |
| Photo to model | Ran on an RTX 4080; tried with a picture rendered from a game model, not yet a real photograph |

## Limits

- Old saves can keep a shop's earlier stock and a character's earlier stats. Start a new game to be sure.
- A brand-new recruitable mercenary needs quest script work, which itemkit does not do.
- A new model borrows the old one's attach points (where the magazine, scope and muzzle flash sit), so it
  works best replacing a gun of a similar shape.
- Maps: buildings, terrain and pathfinding cannot be changed yet.
- The older game crashed on start when `EB.exe` was run by itself on the test PC; start it with `E6.exe`.

## Photo to model

One clear side view, muzzle pointing right, whole gun in frame, plain background, soft even light, nothing stuck in the muzzle, at least
1024 pixels wide. One-time setup: install ComfyUI Desktop (NVIDIA card with about 12 GB or more), open
Templates, search "Pixal3D", open "Image to Model" and let it download its models (about 15 GB). That
template uses Meta's DINOv3, whose licence restricts some uses, weapons among them; read it before
publishing what you make.

## For developers

```
python tests/selftest.py "<game folder>" ...   # reads the game, writes only to a temporary folder
python tools/make_release.py                   # builds the download zip with Python inside
```

Plain Python standard library and plain JavaScript; no packages. GPL v3, see `NOTICES.md`.
