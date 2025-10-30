from django import forms
from django.contrib.auth import get_user_model

from .models import (
    OrderItem,
    ColourVariation,
    Product,
    SizeVariation,
    Address
)
import mimetypes

User = get_user_model()


class AddToCartForm(forms.ModelForm):
    quantity = forms.IntegerField(min_value=1)
    size = forms.ModelChoiceField(queryset=SizeVariation.objects.none())
    colour = forms.ModelChoiceField(queryset=ColourVariation.objects.none())

    class Meta:
        model = OrderItem
        fields = ('quantity', 'colour', 'size',)

    def __init__(self, *args, **kwargs):
        self.product_id = kwargs.pop('product_id')
        product = Product.objects.get(id=self.product_id)
        super().__init__(*args, **kwargs)

        self.fields['colour'].queryset = product.available_colours.all()
        self.fields['size'].queryset = product.available_sizes.all()

    def clean(self):
        product = Product.objects.get(id=self.product_id)
        quantity = self.cleaned_data['quantity']
        if product.stock < quantity:
            raise forms.ValidationError(
                f"The maximum stock available is {product.stock}"
            )


class AddressForm(forms.Form):
    selected_shipping_address = forms.ModelChoiceField(
        queryset=Address.objects.none(),
        required=False,
    )
    selected_billing_address = forms.ModelChoiceField(
        queryset=Address.objects.none(),
        required=False,
    )
    billing_city = forms.CharField(required=False)
    shipping_city = forms.CharField(required=False)
    billing_zip_code = forms.CharField(required=False)
    shipping_zip_code = forms.CharField(required=False)

    billing_address_line_1 = forms.CharField(required=False)
    billing_address_line_2 = forms.CharField(required=False)

    shipping_address_line_1 = forms.CharField(required=False)
    shipping_address_line_2 = forms.CharField(required=False)



    def __init__(self, *args, **kwargs):
        user_id = kwargs.pop('user_id')
        super().__init__(*args, **kwargs)

        user = User.objects.get(id=user_id)

        shipping_address_qs = Address.objects.filter(
            user=user,
            address_type=Address.SHIPPING_ADDRESS_TYPE,
        )
        billing_address_qs = Address.objects.filter(
            user=user,
            address_type=Address.BILLING_ADDRESS_TYPE,
        )

        self.fields['selected_shipping_address'].queryset = shipping_address_qs
        self.fields['selected_billing_address'].queryset = billing_address_qs

    def clean(self):
        data = self.cleaned_data

        selected_shipping_address = data.get('selected_shipping_address', None)
        if selected_shipping_address is None:
            if not data.get('shipping_address_line_1', None):
                self.add_error(
                    "shipping_address_line_1",
                    "Please fill in this field"
                )
            if not data.get('shipping_address_line_2', None):
                self.add_error(
                    "shipping_address_line_2",
                    "Please fill in this field",
                )
            if not data.get('shipping_zip_code', None):
                self.add_error(
                    "shipping_zip_code",
                    "Please fill in this field",
                )
            if not data.get('shipping_city', None):
                self.add_error("shipping_city", "Please fill in this field")

        selected_billing_address = data.get('selected_billing_address', None)
        if selected_billing_address is None:
            if not data.get('billing_address_line_1', None):
                self.add_error(
                    "billing_address_line_1",
                    "Please fill in this field"
                )
            if not data.get('billing_address_line_2', None):
                self.add_error(
                    "billing_address_line_2",
                    "Please fill in this field"
                )
            if not data.get('billing_zip_code', None):
                self.add_error(
                    "billing_zip_code",
                    "Please fill in this field"
                )
            if not data.get('billing_city', None):
                self.add_error("billing_city", "Please fill in this field")



class PurchaseOrderForm(forms.Form):
    po_number     = forms.CharField(
        max_length=64, label="PO Number",
        widget=forms.TextInput(attrs={"class": "form-control"})
    )
    company_name  = forms.CharField(
        max_length=160, required=False,
        widget=forms.TextInput(attrs={"class": "form-control"})
    )
    contact_name  = forms.CharField(
        max_length=160, required=False,
        widget=forms.TextInput(attrs={"class": "form-control"})
    )
    contact_email = forms.EmailField(
        required=False,
        widget=forms.EmailInput(attrs={"class": "form-control"})
    )
    notes         = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3})
    )
    attachment    = forms.FileField(
        required=False,
        widget=forms.ClearableFileInput(attrs={"class": "form-control"})
    )

    def clean_attachment(self):
        f = self.cleaned_data.get("attachment")
        if not f:
            return f
        if f.size > 10 * 1024 * 1024:
            raise forms.ValidationError("Attachment too large (max 10MB).")
        ctype = getattr(f, "content_type", None) or mimetypes.guess_type(getattr(f, "name", ""))[0]
        allowed = {"application/pdf", "image/jpeg", "image/png"}
        if ctype and ctype not in allowed:
            raise forms.ValidationError("Only PDF, JPG or PNG files are allowed.")
        return f


class StripePaymentForm(forms.Form):
    selectedCard = forms.CharField()


__all__ = (
    'AddToCartForm',
    'AddressForm',
    'StripePaymentForm',
    'PurchaseOrderForm',
)
