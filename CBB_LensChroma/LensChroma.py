"""LensChroma - lens-style chromatic aberration with colour wheels, for Nuke.

Install: see README.txt. Everything lives in the CBB menu of the node toolbar.

Use it on scene-linear, premultiplied elements, off to the side of the B pipe:

    element -> grade etc. -> lens distortion -> LensChroma -> element input of LensChromaMerge
    plate (untouched) -------------------------------------> plate input of LensChromaMerge

Red, green and blue land in different places, so each needs its own alpha. LensChroma
writes them to the layer chroma_alpha and LensChromaMerge does the over with them.
A normal Merge would use one alpha for all three and dirty every fringe.
Connect the untouched plate to the "plate" input and press Analyse to match its lens.
That input is only read for analysis; it never reaches the output.
"""
import math
import os
import shutil
import sys
import tempfile

import nuke

VERSION = "4.0"
HERE = os.path.dirname(os.path.abspath(__file__))


def _paste(name):
    """Nodes ship as Nuke script files, so they build the same way in every licence."""
    nuke.nodePaste(os.path.join(HERE, "nodes", name).replace("\\", "/"))


def create():
    _paste("LensChroma.nk")


def create_merge():
    _paste("LensChromaMerge.nk")


def test_setup():
    """Known answer: a chart fringed by one LensChroma, ready for a second one to analyse."""
    for n in nuke.selectedNodes():
        n.setSelected(False)
    _paste("test_setup.nk")


def merge_test():
    """Same-colour element over plate. Left: LensChromaMerge, vanishes. Right: normal over, ring."""
    for n in nuke.selectedNodes():
        n.setSelected(False)
    _paste("merge_test.nk")


# ---------------------------------------------------------------- plate matching
def _solver():
    """Import the solver, using numpy from LensChroma/vendor if Nuke has none of its own."""
    system = {"win32": "windows", "darwin": "mac"}.get(sys.platform, "linux")
    vendor = os.path.join(HERE, "vendor", "%s_py%d%d" % ((system,) + sys.version_info[:2]))
    for path in (HERE, vendor):
        if path not in sys.path:
            sys.path.append(path)
    try:
        import numpy  # noqa: F401
    except ImportError as error:
        raise RuntimeError(
            "Analyse needs numpy, a free maths library. This copy of LensChroma has it built in "
            "for Nuke 17 on Windows, Linux and Apple silicon Macs, but it could not be loaded.\n\n"
            "Looked in: %s\n\n%s" % (vendor, error))
    import lenschroma_solve
    return lenschroma_solve


def _render_plate(g, plate, frames, folder):
    """Write a few uncompressed linear EXRs with a temporary Write, then remove it."""
    parent = g.parent() if hasattr(g, "parent") else nuke.root()
    parent.begin()
    write = None
    try:
        write = nuke.nodes.Write(inputs=[plate])
        write["channels"].setValue("rgb")
        write["file"].setValue(folder.replace("\\", "/") + "/plate.%04d.exr")
        write["file_type"].setValue("exr")
        write["raw"].setValue(True)
        write["datatype"].setValue("32 bit float")
        write["compression"].setValue("none")
        if len(nuke.views()) > 1:
            write["views"].setValue(nuke.thisView())
        for f in frames:
            nuke.execute(write, f, f)
    finally:
        if write is not None:
            nuke.delete(write)
        parent.end()
    return [os.path.join(folder, "plate.%04d.exr" % f) for f in frames]


def _spread(first, last, count):
    first, last = min(first, last), max(first, last)
    count = max(1, min(int(count), 12, last - first + 1))
    if count == 1:
        return [(first + last) // 2]
    return sorted({int(round(first + (last - first) * i / float(count - 1))) for i in range(count)})


def _apply(g, solver, data):
    nums = [float(x) for x in data.split()]
    softness = tuple(g[n].value() for n in ("density", "core", "tail"))
    for name, value in solver.knobs(nums[1:9], nums[0], softness, nums[9] if len(nums) > 9 else 1.).items():
        k = g[name]
        if k.isAnimated():
            k.clearAnimated()
        k.setValue(value)


def _current(g):
    """Nodes keep the version they were made with; only v4 nodes have the lens detail knobs."""
    if g.knob("lens_detail"):
        return True
    nuke.message("This LensChroma node is from an older version, so it can't use the new "
                 "matching.\n\nAdd a fresh one from the CBB menu and analyse with that. "
                 "This one will keep rendering exactly as it does now.")
    return False


def _squeeze(plate):
    """(pixel aspect to allow for, where it came from). A Read can pass a squeezed plate on as
    square pixels even when its format says 2, so fall back on the project settings."""
    aspect = plate.pixelAspect()
    if abs(aspect - 1) > .01:
        return aspect, "the plate"
    project = nuke.root().format()
    aspect = project.pixelAspect()
    if abs(aspect - 1) > .01:
        # a plate that is already wider by that much has been desqueezed
        wider = math.log(plate.width() * project.height() / float(plate.height() * project.width()))
        if abs(wider) <= abs(wider - math.log(aspect)):
            return aspect, "the project settings"
    return 1.0, ""


def squeeze_from_input(g):
    """Button: set the squeeze from the plate, or the element if there is no plate."""
    source = g.input(1) or g.input(0)
    if source is None:
        nuke.message("Connect the plate or an element first.")
        return
    g["squeeze"].setValue(_squeeze(source)[0])


def _too_big(plate):
    w, h = plate.width(), plate.height()
    if nuke.env.get("nc") and (w > 1920 or h > 1080):
        nuke.message("Nuke Non-commercial can't render anything bigger than 1920 x 1080, and "
                     "Analyse has to render your plate to measure it. This one is %d x %d.\n\n"
                     "Try a plate that is HD or smaller. Don't shrink a bigger one: that "
                     "shrinks the fringing too." % (w, h))
        return True
    return False


def analyse(g):
    """Button: measure the plate input and fill in the knobs."""
    if not _current(g):
        return
    plate = g.input(1)
    if plate is None:
        text = "Connect the original plate to the 'plate' input first."
        if nuke.env.get("indie") or nuke.env.get("nc"):
            text += ("\n\nIf it is connected, this Nuke licence has hit its limit of 10 nodes "
                     "for Python. Restart Nuke and press Analyse again.")
        nuke.message(text)
        return
    if nuke.root()["proxy"].value():
        nuke.message("Turn proxy mode off first. Aberration has to be measured at full res.")
        return
    if _too_big(plate):
        return
    frames = _spread(int(g["solve_first"].value()), int(g["solve_last"].value()),
                     g["solve_count"].value())
    folder = tempfile.mkdtemp(prefix="lenschroma_")
    task = None
    try:
        solver = _solver()
        paths = _render_plate(g, plate, frames, folder)
        task = nuke.ProgressTask("CBB LensChroma")

        def progress(percent, message):
            if task.isCancelled():
                raise KeyboardInterrupt
            task.setProgress(int(percent))
            task.setMessage(message)
        want = (plate.width(), plate.height())

        def read(path):
            image = solver.read_exr(path)
            if image.shape[1::-1] != want:
                raise RuntimeError("Nuke rendered the plate at %d x %d instead of %d x %d. This "
                                   "licence probably limits the render size." % (image.shape[1::-1] + want))
            return image
        squeeze, origin = _squeeze(plate)
        r = solver.solve((read(p) for p in paths), progress, squeeze)
    except KeyboardInterrupt:
        return
    except Exception as error:
        nuke.message("LensChroma could not analyse the plate.\n\n%s" % error)
        return
    finally:
        del task                                     # closes the progress bar
        shutil.rmtree(folder, ignore_errors=True)

    ok, verdict = solver.trust(r)
    info = ("%s\nred %+.2f px, blue %+.2f px vs green at the corner (+/- %.2f)\n"
            "edges in %d%% of frame, %d frame(s)" % (
                verdict, r["red"], r["blue"], r["error"], round(100 * r["coverage"]), r["frames"]))
    if squeeze != 1:
        info += "\nallowing for a %gx squeeze, from %s" % (squeeze, origin)
    # shifts are in pixels of the element's format, which can differ from the plate's
    scale, (w, h) = 1.0, r["size"]
    source = g.input(0)
    if source is not None and (source.width(), source.height()) != (w, h):
        a, b = source.width() / float(source.height()), w / float(h)
        if abs(a - b) < .01 * b:
            scale = source.width() / float(w)
            info += "\nscaled to the element's resolution (x%.2f)" % scale
        else:
            info += "\nCHECK: element and plate have different framing"
    if verdict.startswith("No measurable"):
        g["solve_info"].setValue(info + "\nknobs left alone")
        return
    data = " ".join("%.6f" % x for x in [scale] + list(r["v"]) + ([squeeze] if squeeze != 1 else []))
    g["solve_data"].setValue(data)
    g["solve_info"].setValue(info)
    _apply(g, solver, data)
    if not ok:
        nuke.message(verdict + "\n\nThe knobs are filled in, but check them against the plate.")


def back_to_solved(g):
    if not _current(g):
        return
    data = g["solve_data"].value()
    if not data:
        nuke.message("Nothing solved yet. Press Analyse plate first.")
        return
    try:
        _apply(g, _solver(), data)
    except Exception as error:
        nuke.message(str(error))


def install():
    """Add LensChroma to the shared CBB menu in the node toolbar."""
    menu = nuke.menu("Nodes").addMenu("CBB", icon="CBB.png")
    menu.addCommand("CBB_LensChroma", "import LensChroma; LensChroma.create()", icon="LensChroma.png")
    menu.addCommand("CBB_LensChromaMerge", "import LensChroma; LensChroma.create_merge()",
                    icon="LensChromaMerge.png")
    menu.addCommand("LensChroma tests/Check the install", "import LensChroma; LensChroma.test_setup()")
    menu.addCommand("LensChroma tests/Why it needs its own merge", "import LensChroma; LensChroma.merge_test()")
