from django.core.management.base import BaseCommand

from contracts.services import refresh_contract_statuses


class Command(BaseCommand):
    help = "Mark active contracts whose end date has passed as expired (run daily via cron)."

    def handle(self, *args, **opts):
        self.stdout.write(f"expired: {refresh_contract_statuses()}")
