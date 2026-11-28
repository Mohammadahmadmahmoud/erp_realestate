"""Generic CRUD factory – keeps every app's views declarative and consistent."""
import csv

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.db.models import ProtectedError
from django.http import HttpResponse
from django.shortcuts import redirect
from django.urls import path, reverse
from django.views.generic import CreateView, DeleteView, DetailView, UpdateView
from django_filters.views import FilterView

from .access import user_can


class ModuleAccessMixin(LoginRequiredMixin, UserPassesTestMixin):
    module = None

    def test_func(self):
        return user_can(self.request.user, self.module)

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied
        return super().handle_no_permission()


class ListView_(ModuleAccessMixin, FilterView):
    template_name = "crud/list.html"
    paginate_by = 25
    columns = []
    title = ""
    singular = ""
    urlbase = ""
    has_detail = True
    can_add = True
    can_delete = True
    can_edit = True
    queryset_select = ()
    summary = None  # optional callable(qs) -> list of (label, value)
    chip_param = None  # filter param rendered as quick pills (e.g. maintenance category)

    def get_chips(self):
        return None

    def get_queryset(self):
        qs = super().get_queryset()
        if self.queryset_select:
            qs = qs.select_related(*self.queryset_select)
        return qs

    def get_context_data(self, **kw):
        ctx = super().get_context_data(**kw)
        ctx.update(
            title=self.title, singular=self.singular, columns=self.columns, urlbase=self.urlbase,
            has_detail=self.has_detail, can_add=self.can_add, can_delete=self.can_delete, can_edit=self.can_edit,
            total=ctx["filter"].qs.count(),
            summary=self._fmt_summary(ctx["filter"].qs),
            chips=self.get_chips(), chip_param=self.chip_param,
            chip_current=self.request.GET.get(self.chip_param or "", ""),
            filter_active=any(v for k, v in self.request.GET.items() if k not in ("page", "export")),
        )
        return ctx

    def _fmt_summary(self, qs):
        if not self.summary:
            return None
        from .columns import fmt_money
        return [(label, str(v) if isinstance(v, int) else fmt_money(v)) for label, v in self.summary(qs)]

    def render_to_response(self, context, **kw):
        if self.request.GET.get("export") == "csv":
            resp = HttpResponse(content_type="text/csv; charset=utf-8-sig")
            resp["Content-Disposition"] = f'attachment; filename="{self.urlbase.split(":")[-1]}.csv"'
            w = csv.writer(resp)
            cols = [c for c in self.columns if c.export]
            w.writerow([c.label for c in cols])
            for obj in context["filter"].qs:
                w.writerow([c.text(obj) for c in cols])
            return resp
        return super().render_to_response(context, **kw)


class FormMixin_(ModuleAccessMixin):
    template_name = "crud/form.html"
    title = ""
    singular = ""
    urlbase = ""
    fieldsets = None
    has_detail = True
    form_class = None

    def get_initial(self):
        initial = super().get_initial()
        if self.form_class is not None:
            for k, v in self.request.GET.items():
                if k in self.form_class.base_fields:
                    initial[k] = v
        return initial

    def get_context_data(self, **kw):
        ctx = super().get_context_data(**kw)
        ctx.update(title=self.title, singular=self.singular, urlbase=self.urlbase, fieldsets=self.fieldsets)
        return ctx

    def get_success_url(self):
        if self.has_detail and hasattr(self.object, "get_absolute_url"):
            return self.object.get_absolute_url()
        return reverse(f"{self.urlbase}_list")

    def form_valid(self, form):
        obj = form.instance
        if hasattr(obj, "created_by_id") and not obj.pk and not obj.created_by_id:
            obj.created_by = self.request.user
        resp = super().form_valid(form)
        messages.success(self.request, f"تم حفظ {self.singular} بنجاح")
        return resp


class DeleteView_(ModuleAccessMixin, DeleteView):
    template_name = "crud/confirm_delete.html"
    title = ""
    singular = ""
    urlbase = ""

    def get_context_data(self, **kw):
        ctx = super().get_context_data(**kw)
        ctx.update(title=self.title, singular=self.singular, urlbase=self.urlbase)
        return ctx

    def get_success_url(self):
        return reverse(f"{self.urlbase}_list")

    def form_valid(self, form):
        try:
            resp = super().form_valid(form)
        except ProtectedError:
            messages.error(self.request, f"لا يمكن حذف {self.singular} لوجود سجلات مرتبطة به. يمكنك تعطيله بدلاً من الحذف.")
            return redirect(self.object.get_absolute_url() if hasattr(self.object, "get_absolute_url") else self.get_success_url())
        messages.success(self.request, f"تم حذف {self.singular}")
        return resp


class DetailView_(ModuleAccessMixin, DetailView):
    template_name = "crud/detail.html"
    title = ""
    singular = ""
    urlbase = ""
    fields = []  # list[Col]
    can_delete = True

    def get_context_data(self, **kw):
        ctx = super().get_context_data(**kw)
        ctx.update(title=self.title, singular=self.singular, urlbase=self.urlbase, fields=self.fields,
                   can_delete=self.can_delete)
        return ctx


def crud_urls(*, base, name, model, form, filterset, columns, module, title, singular, fieldsets=None,
              detail_view=None, detail_fields=None, detail_template=None, can_add=True, can_delete=True,
              select=(), summary=None, qs=None, can_edit=True, list_template=None, form_template=None,
              extra_form_mixin=None, ordering=None, list_mixin=None):
    """Return url patterns: <name>_list/_create/_detail/_update/_delete under `base/`."""
    ns_name = name
    urlbase = None  # resolved later using app namespace; set by caller through `app_name`
    return _build(base, name, model, form, filterset, columns, module, title, singular, fieldsets,
                  detail_view, detail_fields, detail_template, can_add, can_delete, select, summary, qs,
                  can_edit, list_template, form_template, extra_form_mixin, ordering, list_mixin)


def _build(base, name, model, form, filterset, columns, module, title, singular, fieldsets, detail_view,
           detail_fields, detail_template, can_add, can_delete, select, summary, qs, can_edit,
           list_template, form_template, extra_form_mixin, ordering, list_mixin):
    app = model._meta.app_label
    urlbase = f"{app}:{name}"
    has_detail = detail_view is not None or detail_fields is not None

    attrs = dict(model=model, module=module, title=title, singular=singular, urlbase=urlbase)

    list_attrs = dict(attrs, filterset_class=filterset, columns=columns, has_detail=has_detail, can_add=can_add,
                      can_delete=can_delete, can_edit=can_edit, queryset_select=select, summary=staticmethod(summary) if summary else None)
    if list_template:
        list_attrs["template_name"] = list_template
    if qs is not None:
        list_attrs["queryset"] = qs
    elif ordering:
        list_attrs["queryset"] = model.objects.order_by(*ordering)
    List = type(f"{model.__name__}List", (list_mixin, ListView_) if list_mixin else (ListView_,), list_attrs)

    form_attrs = dict(attrs, form_class=form, fieldsets=fieldsets, has_detail=has_detail)
    if form_template:
        form_attrs["template_name"] = form_template
    bases_c = (extra_form_mixin, FormMixin_, CreateView) if extra_form_mixin else (FormMixin_, CreateView)
    bases_u = (extra_form_mixin, FormMixin_, UpdateView) if extra_form_mixin else (FormMixin_, UpdateView)
    Create = type(f"{model.__name__}Create", bases_c, dict(form_attrs, mode="create"))
    Update = type(f"{model.__name__}Update", bases_u, dict(form_attrs, mode="update"))
    Delete = type(f"{model.__name__}Delete", (DeleteView_,), dict(attrs))

    patterns = [path(f"{base}/", List.as_view(), name=f"{name}_list")]
    if can_add:
        patterns.append(path(f"{base}/new/", Create.as_view(), name=f"{name}_create"))
    if has_detail:
        if detail_view is None:
            dattrs = dict(attrs, fields=detail_fields, can_delete=can_delete)
            if detail_template:
                dattrs["template_name"] = detail_template
            detail_view = type(f"{model.__name__}Detail", (DetailView_,), dattrs).as_view()
        patterns.append(path(f"{base}/<int:pk>/", detail_view, name=f"{name}_detail"))
    if can_edit:
        patterns.append(path(f"{base}/<int:pk>/edit/", Update.as_view(), name=f"{name}_update"))
    if can_delete:
        patterns.append(path(f"{base}/<int:pk>/delete/", Delete.as_view(), name=f"{name}_delete"))
    return patterns
