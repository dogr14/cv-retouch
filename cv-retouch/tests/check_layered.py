"""Independent PSD reader check. Optional psd-tools is not a workbench dependency."""
from pathlib import Path
import sys
import tempfile
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src/scripts"))
from project_paths import CHECKS
import source_io as src
import precision_io
import export_image
from PIL import Image

sys.path.append(str(CHECKS/"m44-reader"))
from psd_tools import PSDImage


def run():
    rng=np.random.default_rng(4)
    with tempfile.TemporaryDirectory(dir=CHECKS) as tmp:
        for channels in (3,4):
            for fmt in ("psd","psb"):
                for bits,space in ((8,"sRGB"),(16,"sRGB"),(16,"Display P3")):
                    folder=Path(tmp)/f"{fmt}_{bits}_{channels}_{space}"
                    folder.mkdir()
                    path=folder/"sample.png"
                    a=rng.integers(0,65536,(65,73,channels),np.uint16)
                    icc=precision_io.profile(space)
                    precision_io.png(path,a,icc)
                    Image.fromarray(src.eight(~a)).save(folder/"retouched.png")
                    if bits==16:
                        precision_io.write_master(folder,~a,icc)
                    color=dict(profile=space)
                    if bits==16:
                        color["working_profile"]=space
                    export_image.publish(folder,path,dict(version=1,format=fmt,bit_depth=bits,
                                                          color=color,options=dict(layered=True)))
                    psd=PSDImage.open(folder/("export."+fmt))
                    assert psd.depth==bits and len(psd)==2
                    assert [(l.name,l.visible) for l in psd]==[("Original",False),("Retouched",True)]
                    for layer,expected in zip(psd,(a,~a)):
                        if bits==8:
                            expected=src.eight(expected)
                        np.testing.assert_array_equal(np.rint(layer.numpy("color")*(2**bits-1)),expected[:,:,:3])
                        if channels==4:
                            np.testing.assert_array_equal(np.rint(layer.numpy("shape")*(2**bits-1)),expected[:,:,3:])
                    print(folder.name,"OK")


if __name__=="__main__":
    run()
