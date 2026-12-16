"""Control classes of the design class diagram (Figure 5.4, Tables 5.2 and 5.4), one file each.

  SearchController      UC-03, UC-04, UC-05.1-05.3
  CartController        UC-06, UC-07
  OrderController       UC-08, UC-09
  StaffAdminController  UC-10 to UC-15, image index
  AuthController        UC-01, UC-02, logout
  AdvisorController     advisor and compare (extra, outside the 18 use cases)
"""
from .advisor_controller import AdvisorController
from .auth_controller import AuthController
from .cart_controller import CartController
from .order_controller import OrderController
from .search_controller import SearchController
from .staff_admin_controller import StaffAdminController

CONTROLLERS = (SearchController, CartController, OrderController, StaffAdminController, AuthController,
               AdvisorController)
