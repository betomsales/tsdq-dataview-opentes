"""Verificacao limitada de PNGs exportados, sem executar conteudo do pacote."""

from io import BytesIO
import warnings

from PIL import Image, UnidentifiedImageError


MAX_PNG_BYTES = 16 * 1024 * 1024
MAX_PNG_PIXELS = 16_000_000


def validar_figura_png(content):
    if len(content) > MAX_PNG_BYTES:
        raise ValueError("Figura excede 16 MiB.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(content)) as image:
                if image.format != "PNG":
                    raise ValueError("O conteúdo da figura não é PNG.")
                if image.width * image.height > MAX_PNG_PIXELS:
                    raise ValueError("Figura excede 16 milhões de pixels.")
                if getattr(image, "n_frames", 1) != 1:
                    raise ValueError("Somente PNG estático é aceito.")
                image.verify()
            with Image.open(BytesIO(content)) as image:
                image.load()
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as error:
        raise ValueError("PNG inválido ou com dimensões excessivas.") from error
    return content
