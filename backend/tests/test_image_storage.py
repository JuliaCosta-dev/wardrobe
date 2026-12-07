from io import BytesIO

import pytest
from PIL import Image, features

from app.services import image_storage


def image_bytes(
    image_format: str = "PNG",
    size: tuple[int, int] = (100, 100),
    *,
    mode: str = "RGB",
    save_all: bool = False,
) -> bytes:
    color = (30, 80, 160, 128) if mode in {"RGBA", "LA"} else (30, 80, 160)
    image = Image.new(mode, size, color)
    buffer = BytesIO()

    if save_all:
        image.save(
            buffer,
            format=image_format,
            save_all=True,
            append_images=[
                Image.new(
                    mode,
                    size,
                    (160, 80, 30, 128) if mode in {"RGBA", "LA"} else (160, 80, 30),
                )
            ],
        )
    else:
        image.save(buffer, format=image_format)

    return buffer.getvalue()


def test_process_image_converts_transparent_png_to_webp_with_alpha():
    converted, width, height = image_storage.process_image(image_bytes(mode="RGBA"))

    with Image.open(BytesIO(converted)) as result:
        assert result.format == "WEBP"
        assert result.mode == "RGBA"

    assert (width, height) == (100, 100)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"", "vazio"),
        (b"x" * (image_storage.MAX_UPLOAD_SIZE + 1), "8 MB"),
        (image_bytes("BMP"), "Formato inválido"),
        (image_bytes(size=(6001, 2)), "6000 pixels"),
        (image_bytes(size=(5000, 5000)), "20 megapixels"),
    ],
)
def test_process_image_rejects_invalid_size_format_and_dimensions(content, message):
    with pytest.raises(image_storage.ImageValidationError, match=message):
        image_storage.process_image(content)


def test_process_image_rejects_animated_webp():
    if not features.check("webp"):
        pytest.skip("Pillow was built without WebP support.")

    with pytest.raises(image_storage.ImageValidationError, match="animadas"):
        image_storage.process_image(image_bytes("WEBP", save_all=True))


def test_storage_read_delete_and_reject_unsafe_keys(tmp_path, monkeypatch):
    monkeypatch.setattr(image_storage, "GARMENT_STORAGE", tmp_path / "garments")
    key = image_storage.save_image(b"synthetic-webp-bytes")

    assert image_storage.read_image(key) == b"synthetic-webp-bytes"
    image_storage.delete_image(key)

    with pytest.raises(FileNotFoundError):
        image_storage.read_image(key)

    image_storage.delete_image("missing.webp")

    for invalid_key in ("", "../outside.webp", "image.png"):
        with pytest.raises(FileNotFoundError):
            image_storage.read_image(invalid_key)
        with pytest.raises(FileNotFoundError):
            image_storage.delete_image(invalid_key)
