"""StaffAdminController: UC-10 Staff Login to UC-15 Change price (Figure 5.6), plus the image index.
Every operation except the login checks the Staff role before touching data."""
from ..model import DomainError
from .base import Controller, route


class StaffAdminController(Controller):

    @staticmethod
    def need_staff(h):
        u = h.user
        if not u or u['role'] != 'staff':
            raise DomainError('FORBIDDEN', 'Staff login required.', 403)
        return u

    @route('POST', '/api/auth/staff-login')
    def staff_login(self, h, q, body):
        """UC-10 Staff Login."""
        user = self.app.auth.login(str(body.get('login', '')), str(body.get('password', '')), 'staff')
        h.set_cookie('session', self.app.new_session(user))
        return {'user': user}

    @route('GET', '/api/staff/products')
    def list_products(self, h, q, body):
        """UC-11 View List Product and UC-12 See Product Detail (each product with its SKUs)."""
        self.need_staff(h)
        return self.app.staff.list()

    @route('GET', '/api/staff/history')
    def history(self, h, q, body):
        """Description and price history, stock movements."""
        self.need_staff(h)
        return self.app.staff.history()

    @route('PATCH', r'/api/staff/products/(\d+)/description')
    def change_description(self, h, q, body, pid):
        """UC-13 Change Description."""
        u = self.need_staff(h)
        return self.app.staff.change_description(u['id'], pid, body.get('description'), body.get('updated_at'))

    @route('PATCH', r'/api/staff/skus/(\d+)/quantity')
    def adjust_quantity(self, h, q, body, sid):
        """UC-14 Change Quantity."""
        u = self.need_staff(h)
        return self.app.staff.adjust_quantity(u['id'], sid, body.get('delta'), body.get('reason'), body.get('version'))

    @route('PATCH', r'/api/staff/skus/(\d+)/price')
    def change_price(self, h, q, body, sid):
        """UC-15 Change price."""
        u = self.need_staff(h)
        return self.app.staff.change_price(u['id'], sid, body.get('price'), body.get('version'))

    @route('GET', '/api/staff/index/images')
    def index_images(self, h, q, body):
        self.need_staff(h)
        return self.app.index.images()

    @route('POST', '/api/staff/index')
    def rebuild_index(self, h, q, body):
        """Index Builder: rebuild image_embedding (UC-05.3 needs it)."""
        self.need_staff(h)
        return self.app.index.rebuild()

    @route('POST', '/api/staff/index/restore')
    def restore_index(self, h, q, body):
        self.need_staff(h)
        return self.app.index.restore()
