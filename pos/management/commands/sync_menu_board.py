from django.core.management.base import BaseCommand

from pos.catalog_data import sync_full_menu_into_pos_db


class Command(BaseCommand):
    help = 'Sync full Frankie Station menu board (Frankies, Jain, Quesadillas, Fries, Burgers) without deleting orders.'

    def handle(self, *args, **options):
        stats = sync_full_menu_into_pos_db()
        self.stdout.write(self.style.SUCCESS(f'Menu board synced: {stats}'))
