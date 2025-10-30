from typing import Optional

from .models import Order


# def get_or_set_order_session(request) -> Order:
#     order_id: Optional[int] = request.session.get('order_id', None)
#     if order_id is not None:
#         order, _ = Order.objects.get_or_create(id=order_id, ordered=False)
#         request.session['order_id'] = order.id
#     else:
#         order = Order.objects.create()
#         request.session['order_id'] = order.id
#
#     if request.user.is_authenticated and order.user is None:
#         order.user = request.user
#         order.save(update_fields=['user', ])
#     return order

def get_or_set_order_session(request) -> Order:
    order: Optional[Order] = None
    order_id: Optional[int] = request.session.get("order_id")

    if order_id:
        # Only reuse if it exists AND still open (ordered=False)
        order = Order.objects.filter(id=order_id, ordered=False).first()
        if order is None:
            # stale or checked-out cart id; remove from session
            request.session.pop("order_id", None)

    if order is None:
        # create a fresh open cart
        order = Order.objects.create(
            user=request.user if request.user.is_authenticated else None
        )
        request.session["order_id"] = order.id
    else:
        # attach user if missing
        if request.user.is_authenticated and order.user_id is None:
            order.user = request.user
            order.save(update_fields=["user"])

    return order

__all__ = ('get_or_set_order_session',)
