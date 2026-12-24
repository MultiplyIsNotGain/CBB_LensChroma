# CBB_LensChroma

Chromatic aberration for Nuke, matched to the lens your plate was shot on.

For Nuke 17 and above. Made by Mark Gordon, [couldbebetter.art](https://couldbebetter.art).

## Install

1. Download `CBB_LensChroma.zip` from the [latest release](https://github.com/MultiplyIsNotGain/CBB_LensChroma/releases/latest) and unzip it.
2. Copy the `CBB_LensChroma` folder into your `.nuke` folder.
3. Add this line to `.nuke/init.py` (create the file if needed):

   ```python
   nuke.pluginAddPath('./CBB_LensChroma')
   ```

4. Restart Nuke. It is under CBB in the node toolbar.

Full notes are in [README.txt](CBB_LensChroma/README.txt).

## Licence

[MIT](LICENSE). Free to use, change and share, including on commercial work. Keep the copyright notice.

The release includes numpy, which has its own licence in the `vendor` folder. It is not in this repository, so install from the release rather than from the source code.
