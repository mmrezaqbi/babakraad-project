from django import forms

from .models import Order


class CheckoutForm(forms.ModelForm):
    class Meta:
        model = Order
        fields = [
            "first_name", "last_name", "phone", "email", "country", "province", "city",
            "address", "address_line2", "postal_code", "note", "payment_method",
        ]
        widgets = {"note": forms.Textarea(attrs={"rows": 3})}
