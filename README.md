# Modstash

Mods for any game, straight from git. No uploads, no accounts. Every mod is a git repo.

## Add your mod

1. Make a repo with a `mod.json` and your mod's zip.
2. Add your repo to `mods.txt` here and open a pull request.
3. The bot checks it. If John says yes, it goes live after merge.

To update a mod, push to your own repo with a new version. The site checks every 6 hours.

### Any game

```json
{
  "name": "Cool Mod",
  "author": "you",
  "game": "Minecraft",
  "version": "1.0.0",
  "description": "What it does.",
  "thumbnail": "thumbnail.jpg",
  "download": "mod/mod.zip"
}
```

### BONELAB

Same thing, but use `quest` and/or `pc` instead of `download`, and add your pallet's `barcode`.
BONELAB mods also show up inside the game. Copy [spice-cake](https://github.com/clrealy/spice-cake) to start.

### BONELAB code mods

Add `"type": "code"` and use `download` instead of `quest`. No barcode needed.
They don't show up inside the game, people download the zip and install it with MelonLoader or LemonLoader.
Put your source code in the repo too, so people can see what it does.

Zip over 100 MB? Put it in a GitHub Release and use its https link.

## What the bot checks

- The zip opens and has no unsafe file paths
- A new zip needs a new version
- Mods with programs in them get a warning on the site
- BONELAB: `barcode` and `version` match the pallet, one repo per barcode, no programs unless it is a code mod

The bot can't tell if a program is a virus. Look at who made it before you merge.

## Change the name or address

Edit `config.json`.
