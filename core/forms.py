from django import forms

from .models import CompanySettings


def style_form(form):
    """Apply Bootstrap classes, date pickers and searchable selects to every field."""
    for name, field in form.fields.items():
        w = field.widget
        if isinstance(field, forms.ModelChoiceField) and field.empty_label not in (None, "الكل"):
            field.empty_label = "اختر…"
        elif isinstance(field, forms.ChoiceField) and not isinstance(field, forms.MultipleChoiceField) and field.choices \
                and field.choices[0][0] == "" and field.choices[0][1] != "الكل":
            field.choices = [("", "اختر…")] + list(field.choices)[1:]
        css = w.attrs.get("class", "")
        if isinstance(w, forms.CheckboxInput):
            cls = "form-check-input"
        elif isinstance(w, (forms.Select, forms.SelectMultiple)):
            cls = "form-select"
            if isinstance(field, (forms.ModelChoiceField, forms.ChoiceField)):
                w.attrs["data-ts"] = "1"
        elif isinstance(w, forms.FileInput):
            cls = "form-control"
        else:
            cls = "form-control"
        if cls not in css:
            w.attrs["class"] = f"{css} {cls}".strip()
        if isinstance(field, forms.DateField) and not isinstance(w, forms.DateInput):
            field.widget = forms.DateInput(format="%Y-%m-%d", attrs={**w.attrs, "type": "date"})
        elif isinstance(w, forms.DateInput):
            w.input_type = "date"
            w.format = "%Y-%m-%d"
        if isinstance(w, forms.Textarea):
            w.attrs.setdefault("rows", 3)


class StyledModelForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_form(self)


class CompanySettingsForm(StyledModelForm):
    class Meta:
        model = CompanySettings
        fields = ["name", "trn", "address", "phone", "email", "logo", "vat_rate", "currency", "currency_name",
                  "default_terms"]
        widgets = {"default_terms": forms.Textarea(attrs={"rows": 12})}
