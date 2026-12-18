"""Exercise upload failure boundaries in an isolated copy of Veyl using Null."""
import os
from pathlib import Path
import runpy
import shutil
import tempfile

HERE = Path(__file__).resolve().parent


def inject(root):
    render = root.parent / "veyl/src/render"
    # With one existing entry, adding SIZE_MAX must hit checked count overflow
    # before any allocation. Exercise the original error and retirement arms.
    changes = [
        ("rhift_cache", "match self.slots.try_reserve(1) {",
         "let extra = if (id == 61) { ~(0 as usize) } else { 1 as usize };\n"
         "    match self.slots.try_reserve(extra) {"),
        # Shorten the borrowed payload after begin and after the first atlas
        # barrier respectively. The normal validation and abandon paths run.
        ("rhift_renderer", "match ctx.upload_texture(tex, pixels,",
         "let data = if (pixels.len() == 12) { pixels[0..11] } else { pixels };\n"
         "    match ctx.upload_texture(tex, data,"),
        ("rhift_renderer", "match self.res.glyph_atlas.copy_region<B>(GLYPH_ATLAS_SLOT_ID, &mut ctx, region, alpha)",
         "let data = if (self.last_sub.serial.repr() == 4) { alpha[0..0] } else { alpha };\n"
         "            match self.res.glyph_atlas.copy_region<B>(GLYPH_ATLAS_SLOT_ID, &mut ctx, region, data)"),
    ]
    for name, old, new in changes:
        path = render / (name + ".agni")
        source = path.read_text(encoding="utf-8")
        if source.count(old) != 1:
            raise ValueError(f"Expected exactly one injection site for {old}")
        path.write_text(source.replace(old, new), encoding="utf-8")


if __name__ == "__main__":
    run = runpy.run_path(str(HERE / "veyl_upload_parity.py"))["run"]
    tool = shutil.which(os.environ.get("AGNI_BIN", "agni"))
    if not tool:
        raise SystemExit("Set AGNI_BIN to the Agni executable")
    with tempfile.TemporaryDirectory(prefix="rhift-upload-errors-") as tmp:
        output = run(HERE.parents[2], Path(tool).resolve(), Path(tmp),
                     HERE / "fixtures/veyl_failures.agni.in", inject)
    if "VEYL_UPLOAD_RECOVERY_OK" not in output.splitlines():
        raise RuntimeError(output[-2500:])
    print("VEYL_UPLOAD_RECOVERY_OK")
