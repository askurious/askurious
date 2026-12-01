"""Generated images as WebP at quality 80 (Philipp, 2026-10-08): stored so, the Zenodo package with JPEG again.
The older JPEGs were converted once on the server (2026-12-01)."""
import io
import os

from PIL import Image

from app.extensions import db
from app.models import Asset, Item


def _jpeg(size=(1024, 1024)):
    out = io.BytesIO()
    Image.new("RGB", size, (120, 160, 200)).save(out, format="JPEG", quality=85)
    return out.getvalue()


def test_generated_images_are_stored_as_webp_at_their_resolution(app):
    from app import media

    png = io.BytesIO()
    Image.new("RGBA", (1024, 1024), (0, 0, 0, 0)).save(png, format="PNG")
    out = media.optimize(png.getvalue())
    img = Image.open(io.BytesIO(out))
    assert img.format == "WEBP" and img.size == (1024, 1024) and img.getpixel((5, 5)) == (255, 255, 255)
    assert media._sniff(out) == "webp"


def test_zenodo_gets_jpeg_of_a_webp_image(app, client, survey):
    from app import media, zenodo

    with app.app_context():
        s = db.session.get(Item, 1).block.survey
        name = media.save_bytes(s, media.optimize(_jpeg()))
        assert name.endswith(".webp")
        db.session.add(Asset(item_id=1, filename=name, source="ai", status=Asset.APPROVED))
        db.session.commit()
        packed = zenodo.images(s)[0][1]
    import zipfile

    names = zipfile.ZipFile(io.BytesIO(packed)).namelist()
    assert any(n.endswith(".jpg") for n in names) and not any(n.endswith(".webp") for n in names)
    assert os.path.splitext(names[0])[1] in (".jpg", ".csv")
