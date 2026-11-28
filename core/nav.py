# (label, icon, url name, module, path prefix to mark active)
NAV = [
    ("الرئيسية", [
        ("لوحة التحكم", "bi-speedometer2", "core:dashboard", "dashboard", "/"),
    ]),
    ("العقارات", [
        ("الملاك", "bi-person-badge", "properties:owner_list", "properties", "/owners"),
        ("العقارات", "bi-buildings", "properties:property_list", "properties", "/buildings"),
        ("الوحدات", "bi-door-open", "properties:unit_list", "properties", "/units"),
    ]),
    ("العملاء", [
        ("المستأجرون", "bi-people", "parties:tenant_list", "parties", "/tenants"),
        ("السماسرة", "bi-briefcase", "parties:broker_list", "parties", "/brokers"),
    ]),
    ("العقود", [
        ("العقود", "bi-file-earmark-text", "contracts:contract_list", "contracts", "/contracts"),
        ("جدول الدفعات", "bi-calendar2-check", "contracts:installment_list", "contracts", "/installments"),
        ("سندات التسليم", "bi-key", "contracts:delivery_list", "contracts", "/delivery"),
    ]),
    ("المحاسبة", [
        ("سندات القبض", "bi-receipt", "accounting:receipt_list", "accounting", "/receipts"),
        ("سندات الصرف", "bi-cash-stack", "accounting:payment_list", "accounting", "/payments"),
        ("العمولات", "bi-percent", "accounting:commission_list", "accounting", "/commissions"),
        ("الحسابات البنكية", "bi-bank", "accounting:bank_list", "accounting", "/banks"),
        ("التقارير", "bi-graph-up-arrow", "accounting:reports", "reports", "/reports"),
    ]),
    ("الصيانة", [
        ("طلبات الصيانة", "bi-tools", "maintenance:request_list", "maintenance", "/maintenance/requests"),
        ("فواتير الصيانة والخدمات", "bi-receipt-cutoff", "maintenance:invoice_list", "maintenance", "/maintenance/invoices"),
        ("المتابعة الدورية", "bi-arrow-repeat", "maintenance:schedule_list", "maintenance", "/maintenance/schedules"),
        ("المقاولون والموردون", "bi-person-gear", "maintenance:vendor_list", "maintenance", "/maintenance/vendors"),
        ("أقسام الصيانة", "bi-diagram-3", "maintenance:category_list", "maintenance", "/maintenance/categories"),
    ]),
]
