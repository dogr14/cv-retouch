"""Install the pinned YuNet model and upstream license without replacing local files."""
from pathlib import Path
import hashlib
import urllib.request

root = Path(__file__).resolve().parents[1]/'local/models'
name = 'face_detection_yunet_2023mar.onnx'
expected = '8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4'
base = 'opencv/opencv_zoo/main/models/face_detection_yunet/'


def install(path, url, checksum=None):
    if path.exists():
        data = path.read_bytes()
    else:
        with urllib.request.urlopen(url, timeout=30) as response:
            data = response.read()
    if checksum and hashlib.sha256(data).hexdigest() != checksum:
        raise ValueError('Unexpected YuNet digest')
    if not path.exists():
        with path.open('xb') as target:
            target.write(data)
    print(path.name, len(data))


if __name__ == '__main__':
    root.mkdir(parents=True, exist_ok=True)
    install(root/'LICENSE-YuNet.txt', 'https://raw.githubusercontent.com/'+base+'LICENSE')
    install(root/name, 'https://media.githubusercontent.com/media/'+base+name, expected)
