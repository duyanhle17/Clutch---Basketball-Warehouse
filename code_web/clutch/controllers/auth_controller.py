"""AuthController: customer accounts (UC-01 Sign Up, UC-02 Login) and logout. Staff login is in
StaffAdminController (UC-10)."""
from .base import Controller, route


class AuthController(Controller):

    @route('GET', '/api/auth/me')
    def me(self, h, q, body):
        return {'user': h.user}

    @route('POST', '/api/auth/register')
    def register(self, h, q, body):
        """UC-01 Sign Up."""
        user = self.app.auth.register(str(body.get('login', '')), str(body.get('password', '')),
                                      str(body.get('name', '')), str(body.get('phone', '')), body.get('email'))
        h.set_cookie('session', self.app.new_session(user))
        return {'user': user}

    @route('POST', '/api/auth/login')
    def login(self, h, q, body):
        """UC-02 Login."""
        user = self.app.auth.login(str(body.get('login', '')), str(body.get('password', '')), 'customer')
        h.set_cookie('session', self.app.new_session(user))
        return {'user': user}

    @route('POST', '/api/auth/logout')
    def logout(self, h, q, body):
        self.app.sessions.pop(h.cookie('session') or '', None)
        h.set_cookie('session', '', expire=True)
        return {'ok': True}
