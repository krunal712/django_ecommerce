import datetime
import json
from logging import getLogger
from typing import Any, Dict, Union, List
import os
import mimetypes
import stripe
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q
from django.http import (JsonResponse, HttpResponse, HttpResponsePermanentRedirect, HttpResponseRedirect)
from django.shortcuts import (get_object_or_404, reverse, redirect)
from django.utils import timezone
from django.views import generic
from django.views.decorators.csrf import csrf_exempt
from django.core.mail import EmailMessage
from django.contrib.auth.mixins import LoginRequiredMixin
from django.urls import reverse_lazy

from .forms import (
    AddToCartForm,
    AddressForm,
    StripePaymentForm,
)
from .models import (
    Product,
    OrderItem,
    Address,
    Payment,
    Order,
    Category,
    StripePayment,
)
from .utils import get_or_set_order_session
from cart.models import Order, PurchaseOrder
from .forms import PurchaseOrderForm 

logger = getLogger(__name__)

stripe.api_key = settings.STRIPE_SECRET_KEY


class ProductListView(generic.ListView):
    template_name = 'cart/product_list.html'
    paginate_by = 12  # pairs with the per-page selector; see below

    def get_ordering(self):
        sort = self.request.GET.get('sort')
        allowed = {'title', '-title', 'price', '-price', '-created'}
        return sort if sort in allowed else None

    def get_queryset(self):
        qs = Product.objects.all().select_related('primary_category').prefetch_related('secondary_categories')
        category = self.request.GET.get('category')
        if category:
            qs = qs.filter(Q(primary_category__name=category) | Q(secondary_categories__name=category)).distinct()

        ordering = self.get_ordering()
        if ordering:
            qs = qs.order_by(ordering)

        # support per-page override (12/24/48)
        per = self.request.GET.get('per')
        if per and per.isdigit() and int(per) in (12, 24, 48):
            self.paginate_by = int(per)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["categories"] = Category.objects.values("name").order_by("name")
        return ctx



class ProductDetailView(generic.FormView):
    template_name: str = 'cart/product_detail.html'
    form_class = AddToCartForm

    def get_object(self):
        return get_object_or_404(Product, slug=self.kwargs["slug"])

    def get_success_url(self) -> str:
        return reverse("cart:summary")

    def get_form_kwargs(self):
        kwargs = super(ProductDetailView, self).get_form_kwargs()
        kwargs["product_id"] = self.get_object().id
        return kwargs

    def form_valid(self, form):
        order = get_or_set_order_session(self.request)
        product = self.get_object()

        item_filter = order.items.filter(
            product=product,
            colour=form.cleaned_data['colour'],
            size=form.cleaned_data['size'],
        )
        if not item_filter.exists():
            new_item = form.save(commit=False)
            new_item.product = product
            new_item.order = order
            new_item.save()
        else:
            item = item_filter.first()
            item.quantity += int(form.cleaned_data['quantity'])
            item.save()

        return super(ProductDetailView, self).form_valid(form)

    def get_context_data(self, **kwargs) -> Dict[str, Any]:
        context = super(ProductDetailView, self).get_context_data(**kwargs)
        context['product'] = self.get_object()
        return context


class CartView(generic.TemplateView):
    template_name: str = "cart/cart.html"

    def get_context_data(self, **kwargs) -> Dict[str, Any]:
        context = super(CartView, self).get_context_data(**kwargs)
        context["order"] = get_or_set_order_session(self.request)
        return context


class IncreaseQuantityView(generic.View):
    @staticmethod
    def get(request, *args, **kwargs) -> Union[HttpResponsePermanentRedirect, HttpResponseRedirect]:
        order_item = get_object_or_404(OrderItem, id=kwargs['pk'])
        order_item.quantity += 1
        order_item.save(update_fields=['quantity', ])
        return redirect("cart:summary")


class DecreaseQuantityView(generic.View):
    @staticmethod
    def get(request, *args, **kwargs) -> Union[HttpResponsePermanentRedirect, HttpResponseRedirect]:
        order_item = get_object_or_404(OrderItem, id=kwargs['pk'])
        if order_item.quantity <= 1:
            order_item.delete()
        else:
            order_item.quantity -= 1
            order_item.save(update_fields=['quantity', ])
        return redirect("cart:summary")


class RemoveFromCartView(generic.View):
    @staticmethod
    def get(request, *args, **kwargs) -> Union[HttpResponsePermanentRedirect, HttpResponseRedirect]:
        order_item = get_object_or_404(OrderItem, id=kwargs['pk'])
        order_item.delete()
        return redirect("cart:summary")

class CheckoutView(LoginRequiredMixin, generic.FormView):
    template_name = 'cart/checkout.html'
    form_class = AddressForm
    login_url = reverse_lazy('account_login')
    redirect_field_name = 'next'

    def get_success_url(self) -> str:
        return reverse("cart:payment")  # keeps your card/Stripe flow

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["order"] = get_or_set_order_session(self.request)  # <-- make 'order' available to template
        return ctx

    def form_valid(self, form):
        order = get_or_set_order_session(self.request)
        selected_shipping_address = form.cleaned_data.get('selected_shipping_address')
        selected_billing_address  = form.cleaned_data.get('selected_billing_address')

        if selected_shipping_address:
            order.shipping_address = selected_shipping_address
        else:
            order.shipping_address = Address.objects.create(
                address_type=Address.SHIPPING_ADDRESS_TYPE,
                user=self.request.user,
                address_line_1=form.cleaned_data['shipping_address_line_1'],
                address_line_2=form.cleaned_data['shipping_address_line_2'],
                zip_code=form.cleaned_data['shipping_zip_code'],
                city=form.cleaned_data['shipping_city'],
            )

        if selected_billing_address:
            order.billing_address = selected_billing_address
        else:
            order.billing_address = Address.objects.create(
                address_type=Address.BILLING_ADDRESS_TYPE,
                user=self.request.user,
                address_line_1=form.cleaned_data['billing_address_line_1'],
                address_line_2=form.cleaned_data['billing_address_line_2'],
                zip_code=form.cleaned_data['billing_zip_code'],
                city=form.cleaned_data['billing_city'],
            )

        order.save()
        messages.info(self.request, "You have successfully added your addresses")
        return super().form_valid(form)

    def get_form_kwargs(self) -> Dict[str, Any]:
        kwargs = super(CheckoutView, self).get_form_kwargs()
        kwargs["user_id"] = self.request.user.id
        return kwargs

    def get_context_data(self, **kwargs) -> Dict[str, Any]:
        context = super(CheckoutView, self).get_context_data(**kwargs)
        context["order"] = get_or_set_order_session(self.request)
        return context


class PaymentView(generic.TemplateView):
    template_name: str = 'cart/payment.html'

    def get_context_data(self, **kwargs) -> Dict[str, Any]:
        context = super(PaymentView, self).get_context_data(**kwargs)
        context["PAYPAL_CLIENT_ID"] = settings.PAYPAL_CLIENT_ID
        context['order'] = get_or_set_order_session(self.request)
        context['CALLBACK_URL'] = self.request.build_absolute_uri(
            location=reverse("cart:thank-you")
        )
        return context


class StripePaymentView(generic.FormView):
    template_name: str = 'cart/stripe_payment.html'
    form_class = StripePaymentForm

    def form_valid(self, form):
        payment_method = form.cleaned_data["selectedCard"]
        if payment_method != "newCard":
            try:
                order = get_or_set_order_session(self.request)
                payment_intent = stripe.PaymentIntent.create(
                    amount=order.get_raw_total(),
                    currency='usd',
                    customer=self.request.user.customer.stripe_customer_id,
                    payment_method=payment_method,
                    off_session=True,
                    confirm=True,
                )
                payment_record, _ = StripePayment.objects.get_or_create(
                    order=order,
                )
                payment_record.payment_intent_id = payment_intent["id"]
                payment_record.amount = order.get_total()
                payment_record.save(update_fields=['payment_intent_id', 'amount', ])
            except stripe.error.CardError as e:
                err = e.error
                # Error code will be authentication_required if authentication is needed
                logger.debug("Code is: %s" % err.code)
                stripe.PaymentIntent.retrieve(err.payment_intent['id'])
                messages.warning(self.request, "Code is: %s" % err.code)
        return redirect("/")

    def get_context_data(self, **kwargs):
        user = self.request.user
        if not user.customer.stripe_customer_id:
            stripe_customer = stripe.Customer.create(email=user.email)
            user.customer.stripe_customer_id = stripe_customer["id"]
            user.customer.save(update_fields=['stripe_customer_id'], )

        order = get_or_set_order_session(self.request)

        payment_intent = stripe.PaymentIntent.create(
            amount=order.get_raw_total(),
            currency='usd',
            customer=user.customer.stripe_customer_id,
        )

        payment_record, _ = StripePayment.objects.get_or_create(order=order, )
        payment_record.payment_intent_id = payment_intent["id"],
        payment_record.amount = order.get_total()
        payment_record.save(update_fields=['amount', 'payment_intent_id', ])

        cards = stripe.PaymentMethod.list(
            customer=user.customer.stripe_customer_id,
            type="card",
        )
        payment_methods: List[Dict[str, Any]] = [{
            "last4": card["card"]["last4"],
            "brand": card["card"]["brand"],
            "exp_month": card["card"]["exp_month"],
            "exp_year": card["card"]["exp_year"],
            "pm_id": card["id"]
        } for card in cards]
        context = super(StripePaymentView, self).get_context_data(**kwargs)
        context["STRIPE_PUBLIC_KEY"] = settings.STRIPE_PUBLIC_KEY
        context["client_secret"] = payment_intent["client_secret"]
        context["payment_methods"] = payment_methods
        return context


class ConfirmOrderView(generic.View):
    @staticmethod
    def post(request, *args, **kwargs) -> JsonResponse:
        order = get_or_set_order_session(request)
        body = json.loads(request.body)
        Payment.objects.create(
            order=order,
            successful=True,
            raw_response=json.dumps(body),
            amount=float(body["purchase_units"][0]["amount"]["value"]),
            payment_method=Payment.PAYPAL_PAYMENT_METHOD,
        )
        order.ordered = True
        order.ordered_date = datetime.date.today()
        order.save(update_fields=['ordered', 'ordered_date', ])
        return JsonResponse({"data": "Success"})


class ThankYouView(generic.TemplateView):
    template_name: str = 'cart/thanks.html'


class OrderDetailView(LoginRequiredMixin, generic.DetailView):
    template_name: str = 'order.html'
    queryset = Order.objects.all()
    context_object_name: str = 'order'


# If you are testing your webhook locally with the Stripe CLI you
# can find the endpoint's secret by running `stripe listen`
# Otherwise, find your endpoint's secret in your webhook settings in the Developer Dashboard

@csrf_exempt
def stripe_webhook_view(request):
    endpoint_secret = settings.STRIPE_WEBHOOK_SECRET
    payload = request.body
    sig_header = request.META['HTTP_STRIPE_SIGNATURE']
    event = None

    try:
        event = stripe.Webhook.construct_event(
            payload, sig_header, endpoint_secret
        )
        logger.debug(event)
    except ValueError as e:
        # Invalid payload
        return HttpResponse(status=400)
    except stripe.error.SignatureVerificationError as e:
        # Invalid signature
        return HttpResponse(status=400)

    # Handle the event
    if event.type == 'payment_intent.succeeded':
        payment_intent = event.data.object  # contains a stripe.PaymentIntent
        stripe_payment = StripePayment.objects.get(
            payment_intent_id=payment_intent["id"],
        )
        stripe_payment.successful = True
        stripe_payment.save()
        order = stripe_payment.order
        order.ordered = True
        order.ordered_date = timezone.now()
        order.save()
    else:
        # Unexpected event type
        return HttpResponse(status=400)

    return HttpResponse(status=200)


# ---------- NEW: Checkout via Purchase Order ----------
class PurchaseOrderCheckoutView(LoginRequiredMixin, generic.FormView):
    """
    /cart/checkout/po/<order_id>/
    """
    template_name = 'cart/checkout_po.html'
    form_class = PurchaseOrderForm
    login_url = reverse_lazy('account_login')
    redirect_field_name = 'next'

    def dispatch(self, request, *args, **kwargs):
        self.order = get_object_or_404(
            Order.objects.prefetch_related("items__product"),
            pk=kwargs.get("order_id"),
            user=request.user,
            ordered=False,
        )
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["order"] = self.order
        return ctx

    def get_success_url(self):
        return reverse("profile")  # or a thank-you page

    def form_valid(self, form):
        po = PurchaseOrder.objects.create(
            order=self.order,
            user=self.request.user,
            po_number=form.cleaned_data["po_number"],
            company_name=form.cleaned_data.get("company_name", ""),
            contact_name=form.cleaned_data.get("contact_name", ""),
            contact_email=form.cleaned_data.get("contact_email", ""),
            notes=form.cleaned_data.get("notes", ""),
        )

        uploaded = form.cleaned_data.get("attachment")

        notify_to = getattr(settings, "PO_NOTIFY_EMAIL",
                            getattr(settings, "NOTIFY_EMAIL", settings.DEFAULT_FROM_EMAIL))
        subject = f"[PO Checkout] {po.po_number} for {self.order.reference_number}"

        lines = [
            f"Order: {self.order.reference_number}",
            f"User: {self.request.user.get_username()} (id={self.request.user.pk})",
            f"PO Number: {po.po_number}",
            f"Company: {po.company_name}",
            f"Contact: {po.contact_name}",
            f"Contact Email: {po.contact_email}",
            "",
            "Items:",
        ]
        for item in self.order.items.select_related("product"):
            lines.append(f" - {item.quantity} x {item.product.title} @ {item.get_total_item_price()}")

        lines += ["", f"Subtotal: {self.order.get_subtotal()}", f"Total:    {self.order.get_total()}",
                  "", "Notes:", po.notes or "(none)"]
        body = "\n".join(lines)

        email = EmailMessage(
            subject=subject,
            body=body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[notify_to],
        )

        if uploaded:
            uploaded.seek(0)
            mime = getattr(uploaded, "content_type", None) or mimetypes.guess_type(uploaded.name)[0] or "application/octet-stream"
            email.attach(os.path.basename(uploaded.name), uploaded.read(), mime)
            uploaded.seek(0)

        email.send(fail_silently=False)
        po.mark_emailed(recipient_email=notify_to)

        if uploaded:
            po.attachment = uploaded
            po.save(update_fields=["attachment"])

        # mark order complete & clear cart session
        self.order.ordered = True
        self.order.ordered_date = timezone.now()
        self.order.save(update_fields=["ordered", "ordered_date"])
        self.request.session.pop("order_id", None)

        messages.success(self.request, "Your PO has been submitted. We’ll process it shortly.")
        return super().form_valid(form)



__all__ = (
    'ProductListView',
    'ProductDetailView',
    'CartView',
    'IncreaseQuantityView',
    'DecreaseQuantityView',
    'RemoveFromCartView',
    'CheckoutView',
    'PaymentView',
    'StripePaymentView',
    'ConfirmOrderView',
    'ThankYouView',
    'OrderDetailView',
    'PurchaseOrderCheckoutView',

    'stripe_webhook_view',
)
