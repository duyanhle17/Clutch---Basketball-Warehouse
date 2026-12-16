"""Shared parts of the Control classes (Table 5.4): the @route marker and the Controller base class."""


def route(method, pattern):
    """Mark a controller method as the handler of one HTTP method and URL pattern."""
    def deco(fn):
        fn.route = (method, pattern)
        return fn
    return deco


class Controller:
    """A Control class: authenticates the caller, validates the request at the boundary and calls one
    Service operation. Every handler takes (h, q, body, *url_parts): the HTTP request, the query string
    and the JSON body."""

    def __init__(self, app):
        self.app = app

    def routes(self):
        """(method, pattern, handler) for every @route method, in the order they are written."""
        found = []
        for cls in reversed(type(self).__mro__):
            for name, fn in vars(cls).items():
                if hasattr(fn, 'route'):
                    found.append((*fn.route, getattr(self, name)))
        return found
