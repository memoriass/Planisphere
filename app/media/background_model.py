"""Explicit, locally verified anime segmentation trial; no inference-time fetch."""
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path
from PIL import ImageChops, ImageOps
from app.metadata.local_tagger import check_file
from config.paths import instance_root

MODEL_ID = 'isnet-anime-493cb608'
MODEL_SHA256 = 'f15622d853e8260172812b657053460e20806f04b9e05147d49af7bed31a6e99'
MODEL_URL = 'https://huggingface.co/skytnt/anime-seg/resolve/493cb60893f47441b26ec4fb9a306bce9e342982/isnetis.onnx'
MODEL_SIZE = 176069933


def model_path():
    return instance_root() / 'models' / MODEL_ID / 'model.onnx'


def verified_path():
    path = model_path()
    if not path.is_file():
        raise RuntimeError('本机抠图模型未安装。')
    stat = path.stat()
    if stat.st_size != MODEL_SIZE:
        raise RuntimeError('本机抠图模型大小不正确。')
    check_file(str(path), stat.st_size, stat.st_mtime_ns, MODEL_SHA256)
    return path


def status():
    try:
        if find_spec('rembg') is None or find_spec('onnxruntime') is None:
            raise RuntimeError('本机抠图运行依赖未安装。')
        verified_path()
        return {'available': True, 'model': MODEL_ID, 'trial': True, 'reason': None}
    except (OSError, RuntimeError) as error:
        return {'available': False, 'model': MODEL_ID, 'trial': True, 'reason': str(error)}


@lru_cache(maxsize=1)
def load():
    path = verified_path()
    import onnxruntime as ort
    from rembg.sessions.dis_anime import DisSession
    class VerifiedSession(DisSession):
        @classmethod
        def download_models(cls, *args, **kwargs):
            return str(path)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    return VerifiedSession('isnet-anime', options, providers=['CPUExecutionProvider'])


def remove_background(image):
    source = ImageOps.exif_transpose(image).convert('RGBA')
    mask = load().predict(source)[0].convert('L')
    source.putalpha(ImageChops.multiply(source.getchannel('A'), mask))
    return source
