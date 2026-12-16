"""OrderController: UC-08 Order and UC-09 Track Order (Figure 5.5)."""
import time

from ..model import DomainError
from .base import Controller, route


class OrderController(Controller):

    @route('POST', '/api/orders')
    def place_order(self, h, q, body):
        """UC-08 Order: one transaction in OrderService; request_id stops duplicate orders."""
        return self.app.orders.place_order(h.cart_ref, h.customer_id, body.get('request_id'), body.get('delivery'),
                                           body.get('accepted_total'))

    @route('POST', '/api/orders/track')
    def track_order(self, h, q, body):
        """UC-09 Track Order. Code and phone come in the body, never in the URL; repeated wrong
        lookups are limited (A4)."""
        who = h.client_address[0]
        if not self.app.track_allowed(who):
            raise DomainError('TOO_MANY_ATTEMPTS', 'Too many lookups. Please wait a few minutes and try again.', 429)
        try:
            return self.app.orders.track(str(body.get('code') or ''), str(body.get('phone') or ''))
        except DomainError as e:
            if e.code == 'NOT_FOUND':
                self.app.track_fails.setdefault(who, []).append(time.time())
            raise

    @route('GET', '/api/orders/mine')
    def my_orders(self, h, q, body):
        """UC-09 for a logged-in customer: their own orders."""
        if not h.customer_id:
            raise DomainError('AUTH_REQUIRED', 'Please log in.', 401)
        return self.app.orders.my_orders(h.customer_id)
