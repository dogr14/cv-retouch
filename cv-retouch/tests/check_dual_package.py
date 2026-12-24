"""Optional real dual-version migration using existing frozen DSC_2692 inputs."""
from pathlib import Path
import sys,tempfile
sys.path.insert(0,"src/scripts")
import review_web as w,photo_package as pkg
from color_agent import compose
import hashlib

def pixels(desk,key):
    f=desk.pipeline(key)
    return hashlib.sha256(compose(desk,f,f.view(f.read()))).hexdigest()


with tempfile.TemporaryDirectory(dir="local/checks") as tmp:
    stage=Path(tmp).resolve()
    a=w.Desk(stage/"a",project="a"*32)
    src=Path("local/inputs/DSC_2692.png").resolve()
    history=Path("local/processed").resolve()
    root=a.add(src,history/"m13-study-02/2692",history/"m14-study-02/2692/recipe.json",src.name)
    refined=history/"review-local/refined"/w.portrait_masks.VERSION/root
    fine=a.add(src,refined/"base",refined/"detail/recipe.json",src.name,parent=root)
    for key in (root,fine):
        a.process_steps(dict(action="open",id=key,params=a.items[key]["params"]))
    b=w.Desk(stage/"b",project="b"*32)
    with (stage/"dual.cvproj").open("x+b") as bundle:
        pkg.export_project(a,fine,bundle)
        size=bundle.tell()
        print(size,"bytes")
        bundle.seek(0)
        assert pkg.import_project(b,bundle,size)==fine
    c=w.Desk(b.store,project=b.project["id"])
    c.boot()
    assert c.items[fine]["parent"]==root
    for key in (root,fine):
        output=pixels(c,key)
        assert output==pixels(a,key)
        print("exact match",key,output)
