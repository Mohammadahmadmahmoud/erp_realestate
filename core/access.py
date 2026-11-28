"""Role based access: every module is available to a set of groups (superusers see everything)."""

MANAGER = "الإدارة"
ACCOUNTANT = "المحاسبة"
MAINTENANCE = "الصيانة"

MODULE_GROUPS = {
    "dashboard": {MANAGER, ACCOUNTANT, MAINTENANCE},
    "properties": {MANAGER, ACCOUNTANT, MAINTENANCE},
    "parties": {MANAGER, ACCOUNTANT},
    "contracts": {MANAGER, ACCOUNTANT},
    "accounting": {MANAGER, ACCOUNTANT},
    "reports": {MANAGER, ACCOUNTANT},
    "maintenance": {MANAGER, ACCOUNTANT, MAINTENANCE},
}


def user_can(user, module: str) -> bool:
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    allowed = MODULE_GROUPS.get(module, set())
    return user.groups.filter(name__in=allowed).exists()
