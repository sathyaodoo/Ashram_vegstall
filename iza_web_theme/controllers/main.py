import base64
import hashlib
import io
import logging

from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)

# A logo larger than this is not worth keying pixel by pixel on a web request;
# it is also far larger than anything a company logo needs to be.
MAX_PIXELS = 1_200_000

# How far a pixel may sit from the background colour and still be swept into the
# flood fill. Generous, because the band between a logo's edge and the card it
# was exported on is exactly the range that has to go.
FILL_TOLERANCE = 70

# A pixel this close to any of the sampled background colours is background and
# disappears outright. Logos are often exported onto a card that is not quite
# one flat colour - a 255 white with a 238 band down one side is typical - so
# the test is against every sample, not just the first.
BACKGROUND_NEAR = 24

# Beyond this the pixel is part of the mark and keeps its alpha. Between the two
# it is an antialiased edge and fades, which is what stops the result having a
# hard white fringe.
EDGE_SOFT = 56


class IzaAuthAssets(http.Controller):
    """Public images used by the sign-in page.

    The sign-in page is served to anonymous visitors, so anything it shows has
    to be readable without a session. Odoo solves the same problem for the
    company logo with its own public route (`/web/binary/company_logo`); these
    are the equivalents for the backdrop and for a logo that needs its
    background taken off first.
    """

    # ------------------------------------------------------------------
    # Backdrop
    # ------------------------------------------------------------------

    @http.route(
        '/iza_web_theme/login_background',
        type='http', auth='public', methods=['GET'], website=True, sitemap=False,
    )
    def login_background(self, **kwargs):
        company = request.env.company.sudo()
        # The dedicated image wins; the Apps Menu background is the fallback so
        # a company that has already set one gets a finished sign-in page
        # without configuring anything twice.
        field = 'login_background' if company.login_background else 'background_image'
        if not company[field]:
            return request.not_found()
        return request.env['ir.binary']._get_image_stream_from(
            company, field_name=field
        ).get_response()

    # ------------------------------------------------------------------
    # Logo
    # ------------------------------------------------------------------

    @http.route(
        '/iza_web_theme/login_logo',
        type='http', auth='public', methods=['GET'], website=True, sitemap=False,
    )
    def login_logo(self, **kwargs):
        """The company logo with a flat background taken off.

        Logos are very often exported onto a white card, which is invisible on
        a white page and an obvious rectangle on the sign-in panel. Rather than
        asking for a different file, the flat border is removed here and the
        result is cached - the stored logo is never touched, so nothing else in
        the product sees a modified image.
        """
        company = request.env.company.sudo()
        if not company.logo:
            return request.not_found()

        raw = base64.b64decode(company.logo)
        cached = self._cached_cutout(company, raw)
        if cached is None:
            # Anything unexpected about the image and the original is served:
            # a logo that is slightly wrong is better than no logo at all.
            return request.make_response(raw, [('Content-Type', 'image/png')])

        return request.make_response(cached, [
            ('Content-Type', 'image/png'),
            ('Cache-Control', 'public, max-age=3600'),
        ])

    def _cached_cutout(self, company, raw):
        """The keyed logo, computed once per uploaded image.

        Keyed on a digest of the logo itself, so replacing the logo produces a
        new cache entry and the old one simply stops being asked for.
        """
        digest = hashlib.sha256(raw).hexdigest()[:16]
        name = f'iza_login_logo_{digest}.png'
        Attachment = request.env['ir.attachment'].sudo()

        existing = Attachment.search([
            ('name', '=', name),
            ('res_model', '=', 'res.company'),
            ('res_id', '=', company.id),
        ], limit=1)
        if existing:
            return base64.b64decode(existing.datas)

        cutout = self._remove_flat_background(raw)
        if cutout is None:
            return None

        # Older entries are for logos that are no longer in use.
        Attachment.search([
            ('res_model', '=', 'res.company'),
            ('res_id', '=', company.id),
            ('name', 'like', 'iza_login_logo_%'),
        ]).unlink()
        Attachment.create({
            'name': name,
            'res_model': 'res.company',
            'res_id': company.id,
            'type': 'binary',
            'mimetype': 'image/png',
            'datas': base64.b64encode(cutout),
        })
        return cutout

    def _remove_flat_background(self, raw):
        """Make the flat border around a logo transparent.

        The fill starts from the corners, so only background *connected to the
        edge* is removed - white inside a letter, or inside a mark, is part of
        the logo and stays. Pixels the fill swept up that were not quite the
        background colour are the antialiased edge, and they fade rather than
        being cut, which is what keeps the result from having a white fringe.

        Returns None when the image does not have a flat border to remove, or
        when anything about it cannot be read - the caller then serves the
        original untouched.
        """
        try:
            from PIL import Image, ImageDraw
        except ImportError:  # pragma: no cover - Pillow is an Odoo dependency
            return None

        try:
            image = Image.open(io.BytesIO(raw))
            width, height = image.size
            if width * height > MAX_PIXELS:
                return None
            image = image.convert('RGBA')
        except Exception:  # pragma: no cover - a logo that is not an image
            _logger.warning('Could not read the company logo', exc_info=True)
            return None

        corners = [(0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1)]
        samples = [image.getpixel(point) for point in corners]

        # Already transparent at the edges: there is nothing to take off, and
        # keying it would only risk damaging a logo that is already correct.
        if any(pixel[3] < 250 for pixel in samples):
            return None

        # The corners have to agree, or this is a photograph rather than a logo
        # on a card, and removing "the background" would mean guessing.
        if any(self._distance(pixel, samples[0]) > FILL_TOLERANCE for pixel in samples):
            return None

        original = image.copy()
        marker = (1, 2, 3, 0)
        for point in corners:
            try:
                ImageDraw.floodfill(image, point, marker, thresh=FILL_TOLERANCE)
            except Exception:  # pragma: no cover - degenerate images
                return None

        marked = image.load()
        source = original.load()
        for y in range(height):
            for x in range(width):
                if marked[x, y] != marker:
                    continue
                pixel = source[x, y]
                # How far this pixel is from the nearest background it could
                # have come from, so a card of two slightly different whites
                # still reads as one background.
                distance = min(self._distance(pixel, s) for s in samples)
                if distance <= BACKGROUND_NEAR:
                    marked[x, y] = (pixel[0], pixel[1], pixel[2], 0)
                elif distance >= EDGE_SOFT:
                    # Swept up by the fill but clearly part of the mark: keep it.
                    marked[x, y] = pixel
                else:
                    ramp = (distance - BACKGROUND_NEAR) / (EDGE_SOFT - BACKGROUND_NEAR)
                    marked[x, y] = (pixel[0], pixel[1], pixel[2], int(round(255 * ramp)))

        buffer = io.BytesIO()
        image.save(buffer, format='PNG', optimize=True)
        return buffer.getvalue()

    @staticmethod
    def _distance(pixel, reference):
        """How far apart two colours are, on their widest channel."""
        return max(abs(pixel[index] - reference[index]) for index in range(3))
