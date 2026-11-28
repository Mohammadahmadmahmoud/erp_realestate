import django_filters as df
from django import forms
from django.db.models import Q

from .forms import style_form


class DateInput(forms.DateInput):
    input_type = "date"

    def __init__(self, **kw):
        kw.setdefault("format", "%Y-%m-%d")
        super().__init__(**kw)


def date_filter(field, lookup, label):
    return df.DateFilter(field_name=field, lookup_expr=lookup, label=label, widget=DateInput())


class SearchFilterSet(df.FilterSet):
    """Base filterset: free text `q` across `search_fields` + Bootstrap styling."""

    q = df.CharFilter(method="search", label="بحث", widget=forms.TextInput(attrs={"placeholder": "ابحث بأي بيانات…"}))
    search_fields: tuple = ()

    def search(self, queryset, name, value):
        value = (value or "").strip()
        if not value:
            return queryset
        cond = Q()
        for token in value.split():
            token_q = Q()
            for f in self.search_fields:
                token_q |= Q(**{f"{f}__icontains": token})
            cond &= token_q
        return queryset.filter(cond).distinct()

    @property
    def form(self):
        form = super().form
        for f in form.fields.values():
            if isinstance(f, forms.ModelChoiceField):
                f.empty_label = "الكل"
            elif isinstance(f, forms.ChoiceField) and not isinstance(f, forms.MultipleChoiceField):
                f.choices = [("", "الكل")] + [c for c in f.choices if c[0] not in ("", None)]
        style_form(form)
        return form
