# CBB_LensChroma

Chromatic aberration for Nuke, matched to the lens your plate was shot on.

For Nuke 17 and above. Made by Mark Gordon, [couldbebetter.art](https://couldbebetter.art).

## Install

1. Download `CBB_LensChroma.zip` from the [latest release](https://github.com/MultiplyIsNotGain/CBB_LensChroma/releases/latest) and unzip it. Windows may put one `CBB_LensChroma` folder inside another. You want the one with `menu.py` directly inside it.
2. Open your `.nuke` folder. It is in your user folder. On Windows, press Windows + R and enter `%USERPROFILE%\.nuke`. On Mac and Linux it is `~/.nuke`.
3. Copy the `CBB_LensChroma` folder into `.nuke`.
4. Open `init.py` in `.nuke` with a text editor. If there isn't one, make a new text file called `init.py`. In Windows Notepad, set **Save as type** to **All files**, or it may be saved as `init.py.txt`.
5. Add these lines and save. If `import nuke` is already there, only add the second one. Leave anything else in the file as it is.

   ```python
   import nuke
   nuke.pluginAddPath('./CBB_LensChroma')
   ```

6. Close Nuke completely and open it again. It is under CBB in the node toolbar, or press Tab and type "lenschroma".

**Nothing there?** Nuke may not warn you if the folder is missing. `.nuke` should contain both `init.py` and `CBB_LensChroma/menu.py`.

The [LensChroma guide](CBB_LensChroma/LensChroma%20guide.pdf) shows the install, a quick test and a typical setup in pictures, with tech specs. Short notes are in [README.txt](CBB_LensChroma/README.txt).

## Licence

[MIT](LICENSE). Free to use, change and share, including on commercial work. Keep the copyright notice.

The release includes numpy, which has its own licence in the `vendor` folder. It is not in this repository, so install from the release rather than from the source code.
