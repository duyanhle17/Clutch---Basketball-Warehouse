"""AdvisorController: shoe advisor chat and shoe compare. Extra feature, outside the 18 use cases
(Section 5.10)."""
from ..model import DomainError
from .base import Controller, route


class AdvisorController(Controller):

    @route('POST', '/api/advise')
    def advise(self, h, q, body):
        ctx = body.get('context')
        return self.app.advisor.advise(body.get('need'), context=ctx if isinstance(ctx, list) else None)

    @route('GET', '/api/advise/status')
    def advise_status(self, h, q, body):
        return self.app.advisor.status()

    @route('GET', '/api/compare')
    def compare(self, h, q, body):
        try:
            ids = [int(x) for x in str(q.get('ids') or '').split(',') if x.strip()]
        except ValueError:
            raise DomainError('INVALID_INPUT', 'Invalid product ids.')
        return self.app.advisor.compare(ids)
