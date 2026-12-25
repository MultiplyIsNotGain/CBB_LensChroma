CBB_LensChroma v4.1
CBB tools, by Mark Gordon

Matches the chromatic aberration of the lens a plate was shot on, and applies
it to your elements before the merge. Works offline. For Nuke 17 and above.


INSTALL

  1. Unzip the download.

  2. Open your .nuke folder.
     Windows:     press Windows + R, enter %USERPROFILE%\.nuke
     Mac, Linux:  ~/.nuke

  3. Copy the CBB_LensChroma folder into .nuke.
     If there is one CBB_LensChroma folder inside another, copy the inner one.

  4. Open init.py in .nuke, or make a new text file with that name.
     In Notepad, set Save as type to All files when you save.

  5. Add these lines, and leave anything else in the file as it is.

         import nuke
         nuke.pluginAddPath("./CBB_LensChroma")

  6. Restart Nuke. Look under CBB in the node toolbar,
     or press Tab and type "lenschroma".

  Nothing there? Check that .nuke contains both of these:

         init.py
         CBB_LensChroma/menu.py


WHOLE STUDIO

  Put the folder on a shared drive and add its full path to the studio
  init.py instead. Both nodes save inside the script, so the farm needs
  nothing installed.


CHECK THE INSTALL

  LensChroma guide.pdf shows this test with pictures.

  The test gives LensChroma a checkerboard with aberration already on it.
  LensChroma measures it, then recreates it on a clean checkerboard.
  If it worked, the two look the same.

  1. Run CBB > LensChroma tests > Check the install.
     You don't need a plate.

  2. Open LensChroma_match and press Analyse plate.
     The result should say "Good solve".

  3. Compare its settings with Reference. A typical result:

                       Reference    LensChroma_match
         width (px)    10           9.85
         edge falloff  2            2.05

  4. View Reference, then LensChroma_match. A slight colour difference
     in the corners is normal.


INPUTS

  CBB_LensChroma        element, and the untouched plate for Analyse
  CBB_LensChromaMerge   the fringed element, over the untouched plate


GOOD TO KNOW

  - Squeezed anamorphic plates: Analyse uses the plate's pixel aspect. If the
    plate says square, it uses your project settings. The result says when
    it has allowed for a squeeze.
  - numpy is included for Windows, Linux and Apple silicon Macs. Only
    Analyse and Back to solved use it. Its licence is in the vendor folder.
  - Nodes already in your scripts keep working as they were.
  - Always wipe a match against the plate.


CHANGES

  v4.1  Analyse allows for squeezed anamorphic plates.
        Fixes a wrong WEAK result when the frames it reads are the same.
        Nodes already in your scripts keep their old button. Add a new one
        if you use "from pixel aspect".
