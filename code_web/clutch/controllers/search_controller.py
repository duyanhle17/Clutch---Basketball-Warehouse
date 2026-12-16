"""SearchController: product list and detail (UC-03, UC-04) and search by keyword, voice and image
(UC-05.1, UC-05.2, UC-05.3). Routes the search by mode, as in Section 5.2."""
import base64
import binascii

from ..model import DomainError
from .base import Controller, route


def _decode_base64(data, message):
    try:
        return base64.b64decode(data, validate=True)
    except (ValueError, binascii.Error):
        raise DomainError('INVALID_INPUT', message)


class SearchController(Controller):

    @route('GET', '/api/products')
    def products(self, h, q, body):
        """UC-03 View Products (filter ?kind=SHOE|ACCESSORY)."""
        return self.app.catalog.list(q.get('kind'))

    @route('GET', r'/api/products/(\d+)')
    def product(self, h, q, body, pid):
        """UC-04 View Product."""
        return self.app.catalog.detail(int(pid))

    @route('POST', '/api/search')
    def search(self, h, q, body):
        """UC-05.1 Search by keyword, and UC-05.2 after the customer confirmed the transcript."""
        mode = body.get('mode', 'keyword')
        if mode not in ('keyword', 'voice'):
            raise DomainError('INVALID_INPUT', 'Invalid search mode.')
        return self.app.search.search_text(str(body.get('query', '')), body.get('filters'), mode, body.get('method'))

    @route('GET', '/api/search/status')
    def search_status(self, h, q, body):
        return self.app.text_engine.status()

    @route('POST', '/api/search/voice')
    def search_voice(self, h, q, body):
        """UC-05.2 Search by voice, step 1: recording -> transcript the customer edits and confirms."""
        raw = _decode_base64(str(body.get('audio') or '').split(',', 1)[-1], 'The recording could not be read.')
        return self.app.search.transcribe(raw)

    @route('POST', '/api/search/image')
    def search_image(self, h, q, body):
        """UC-05.3 Search by image."""
        data = str(body.get('image') or '')
        if data.startswith('data:'):
            data = data.split(',', 1)[-1]
        raw = _decode_base64(data, 'The image could not be read.')
        return self.app.search.search_image(raw, body.get('filters'))
