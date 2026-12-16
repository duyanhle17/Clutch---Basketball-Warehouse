"""CartController: UC-06 Add to cart and UC-07 View Cart. The cart belongs to the session cookie, or to
the customer when logged in; no stock is reserved."""
from .base import Controller, route


class CartController(Controller):

    @route('GET', '/api/cart')
    def view_cart(self, h, q, body):
        """UC-07 View Cart."""
        return self.app.cart.view(h.cart_ref, h.customer_id)

    @route('POST', '/api/cart/items')
    def add_to_cart(self, h, q, body):
        """UC-06 Add to cart (the same SKU is merged into one line)."""
        return self.app.cart.set_item(h.cart_ref, h.customer_id, body.get('sku_id'), body.get('quantity'), add=True)

    @route('PUT', '/api/cart/items')
    def set_quantity(self, h, q, body):
        """UC-07: change or remove (quantity 0) a cart line."""
        return self.app.cart.set_item(h.cart_ref, h.customer_id, body.get('sku_id'), body.get('quantity'), add=False)
