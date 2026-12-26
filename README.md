# Oscanner

Scans Genshin Impact artifacts, weapons and characters into GOOD JSON for
[Genshin Optimizer](https://frzyc.github.io/genshin-optimizer/).
It uses only screen capture and mouse clicks: no memory reading, packet capture or game files.
Automated input may still be against the game's terms of service; use it at your own risk.

## Scan

1. In the game: mouse and keyboard mode, English, 16:9 or 16:10, windowed or borderless.
2. Open the bag and clear any filter on the Artifacts and Weapons pages.
3. Start `Oscanner.exe` (it takes a few seconds) and accept the administrator prompt: the game runs
   as administrator, so the scanner has to as well.
4. Choose what to scan, check the names, click **Scan** and let go of the mouse.
5. When you hear a sound, open the character screen and let go again.
6. **Open results** shows the JSON file. Import it in Genshin Optimizer's settings.

The options are kept in `config.json`, next to the .exe. To move the scanner, move the .exe and
`config.json`. If you give it to someone, leave out `config.json` and `output\`: they hold your data.

If the game does not come to the front by itself, click it once when asked. Every run is logged in
`output\last_scan.log`; a run that fails also saves the game view as `output\last_error.png`.

F12, using the mouse, or switching windows stops the scan and saves what was captured as
`..._PARTIAL.json`. Do not import a partial file over your full data. Results go to `output\`,
with a `.warnings.txt` next to them if something needs a check by hand.

For the characters, the scanner asks you to open the character screen when the bag is done (it
presses no keys itself) and waits up to 3 minutes. If that screen is already open, it starts there
and asks for the bag afterwards. It clicks only the Attributes, Constellation and Talents tabs and
the next-character arrow. Talent levels are exported without the constellation bonus, as Genshin
Optimizer expects.

Cards with a warning are saved as pictures in `output\cards\`. They do not show your UID.

Every equipped weapon is exported, whatever its rarity. An owner that cannot be right (unknown
name, wrong weapon type, two weapons on one character) is left empty and listed as a warning.

## From source (Windows, Python 3.11)

    py -3.11 -m venv .venv
    .venv\Scripts\python -m pip install -r requirements-dev.txt

`python -m oscanner` opens the window (start it as administrator). `scan.bat` scans without the window
and takes `--only artifacts|weapons|characters` and `--save-cards` (keep a picture of every card).
`build.bat` builds `Oscanner.exe` in this folder.

## Read artifact screenshots

Put full-window PNGs of the artifact bag (English UI, 16:9 or 16:10) in `samples\`, then:

    .venv\Scripts\python -m oscanner images samples

The JSON is saved in `output\`. Lines starting with `!` are warnings to check by hand.

## Options

The window saves these to `config.json`. Set the names if you renamed those characters
(`manekin_names` takes both Manekin and Manekina; Genshin Optimizer does not support them):

    {"traveler_name": "Lumine", "wanderer_name": "Wanderer", "manekin_names": [], "min_artifact_rarity": 4,
     "min_weapon_rarity": 3, "scan_artifacts": true, "scan_weapons": true, "scan_characters": true}

`min_weapon_rarity` applies to unequipped weapons only.

## Credits

Screen regions, reference colours and the stat-name map come from
[Inventory Kamera](https://github.com/Andrewthe13th/Inventory_Kamera) (MIT); its license is in
`licenses/Inventory_Kamera-LICENSE.txt`. Names come from
[AnimeGameData](https://gitlab.com/Dimbreath/animegamedata2), and valid keys from
[Genshin Optimizer](https://github.com/frzyc/genshin-optimizer) (MIT).
