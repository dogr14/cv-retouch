"""JPEG previews for the local workbench."""
from PIL import Image


def proxy(frame, path, limit):
    """Write an aspect-preserving preview to a file or binary stream."""
    image = Image.fromarray(frame)
    image.thumbnail((limit, limit), Image.Resampling.LANCZOS)
    if image.mode == "RGBA":
        canvas = Image.new("RGB", image.size, (105, 106, 110))
        canvas.paste(image, mask=image.getchannel("A"))
        image = canvas
    image.save(path, format="JPEG", quality=94, subsampling=0)
