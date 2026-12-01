from django import forms
from django.contrib.auth import authenticate, get_user_model, password_validation

User = get_user_model()


class LoginForm(forms.Form):
    email = forms.EmailField(label="ایمیل", max_length=254,
                             error_messages={"invalid": "یک ایمیل معتبر وارد کنید."})
    password = forms.CharField(label="رمز عبور", strip=False, widget=forms.PasswordInput)
    remember = forms.BooleanField(label="مرا به خاطر بسپار", required=False)

    error_messages = {
        "invalid_login": "ایمیل یا رمز عبور اشتباه است.",
        "inactive": "این حساب غیرفعال است.",
    }

    def __init__(self, request=None, *args, **kwargs):
        self.request = request
        self.user_cache = None
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        email, password = cleaned.get("email"), cleaned.get("password")
        if email and password:
            self.user_cache = authenticate(self.request, email=email, password=password)
            if self.user_cache is None:
                inactive = User._default_manager.filter(email__iexact=email.strip(), is_active=False).first()
                if inactive is not None and inactive.check_password(password):
                    raise forms.ValidationError(self.error_messages["inactive"], code="inactive")
                raise forms.ValidationError(self.error_messages["invalid_login"], code="invalid_login")
        return cleaned

    def get_user(self):
        return self.user_cache


class RegisterForm(forms.Form):
    full_name = forms.CharField(label="نام و نام خانوادگی", max_length=150)
    email = forms.EmailField(label="ایمیل", max_length=254)
    password = forms.CharField(label="رمز عبور", strip=False, widget=forms.PasswordInput)
    confirm_password = forms.CharField(label="تکرار رمز عبور", strip=False, widget=forms.PasswordInput)
    terms = forms.BooleanField(
        label="قوانین", error_messages={"required": "برای ساخت حساب باید قوانین را بپذیرید."},
    )

    def clean_full_name(self):
        name = " ".join(self.cleaned_data["full_name"].split())
        if not name:
            raise forms.ValidationError("نام را وارد کنید.")
        return name

    def clean_email(self):
        email = User._default_manager.normalize_email(self.cleaned_data["email"]).lower()
        if User._default_manager.filter(email__iexact=email).exists() or \
                User._default_manager.filter(**{f"{User.USERNAME_FIELD}__iexact": email}).exists():
            raise forms.ValidationError("با این ایمیل قبلاً حساب ساخته شده است. وارد شوید.")
        return email

    def clean(self):
        cleaned = super().clean()
        password, confirm = cleaned.get("password"), cleaned.get("confirm_password")
        if password and confirm and password != confirm:
            self.add_error("confirm_password", "رمز عبور و تکرار آن یکسان نیستند.")
        elif password:
            first, _, last = cleaned.get("full_name", "").partition(" ")
            probe = User(username=cleaned.get("email", ""), email=cleaned.get("email", ""),
                         first_name=first, last_name=last)
            try:
                password_validation.validate_password(password, probe)
            except forms.ValidationError as exc:
                self.add_error("password", exc)
        return cleaned

    def save(self):
        first, _, last = self.cleaned_data["full_name"].partition(" ")
        email = self.cleaned_data["email"]
        return User.objects.create_user(
            username=email,  # email doubles as the username (max 150 chars, unique)
            email=email,
            password=self.cleaned_data["password"],
            first_name=first[:150],
            last_name=last[:150],
        )
