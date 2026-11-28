from django.urls import reverse

from .access import user_can
from .models import CompanySettings
from .nav import NAV


def erp(request):
    if not request.user.is_authenticated:
        return {}
    path = request.path
    groups = []
    for title, items in NAV:
        shown = []
        for label, icon, url_name, module, prefix in items:
            if not user_can(request.user, module):
                continue
            url = reverse(url_name)
            active = (path == "/") if prefix == "/" else path.startswith(prefix)
            shown.append({"label": label, "icon": icon, "url": url, "active": active})
        if shown:
            groups.append({"title": title, "items": shown})
    company = CompanySettings.get()
    return {"nav_groups": groups, "company": company, "currency": company.currency}
