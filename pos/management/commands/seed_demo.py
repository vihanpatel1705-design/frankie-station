from django.core.management.base import BaseCommand

from pos.seed import seed_demo_data


class Command(BaseCommand):
    help = 'Seed Frankie Station demo data into the SQLite database.'

    def add_arguments(self, parser):
        parser.add_argument('--force', action='store_true', help='Reset and re-seed demo data.')

    def handle(self, *args, **options):
        seed_demo_data(force=True)
        self.stdout.write(self.style.SUCCESS('Frankie Station demo data seeded successfully.'))
