from core.forms import StyledModelForm
from .models import Broker, Tenant


class TenantForm(StyledModelForm):
    class Meta:
        model = Tenant
        fields = ["name", "tenant_type", "id_number", "nationality", "trade_license", "tax_number", "phone",
                  "phone2", "email", "address", "notes", "is_active"]


class BrokerForm(StyledModelForm):
    class Meta:
        model = Broker
        fields = ["name", "phone", "email", "id_number", "default_commission_percent", "bank_name", "iban",
                  "notes", "is_active"]
