CBB_LensChroma v4.0
CBB tools, by Mark Gordon

Matches the chromatic aberration of the lens a plate was shot on, and applies
it to your elements before the merge. Works offline. For Nuke 17 and above.


INSTALL
  1. Copy the CBB_LensChroma folder into your .nuke folder.
  2. Add this line to .nuke/init.py (create the file if needed):
         nuke.pluginAddPath("./CBB_LensChroma")
  3. Restart Nuke. It is under CBB in the node toolbar.

WHOLE STUDIO
  Put the folder on a shared drive and add its full path to the studio
  init.py instead. Both nodes save inside the script, so the farm needs
  nothing installed.

CHECK THE INSTALL
  Run CBB > LensChroma tests > Check the install.

INPUTS
  CBB_LensChroma        element, and the untouched plate for Analyse
  CBB_LensChromaMerge   the fringed element, over the untouched plate

GOOD TO KNOW
  - numpy is included for Windows, Linux and Apple silicon Macs. Only
    Analyse and Back to solved use it. Its licence is in the vendor folder.
  - Nodes already in your scripts keep working as they were.
  - Always wipe a match against the plate.
