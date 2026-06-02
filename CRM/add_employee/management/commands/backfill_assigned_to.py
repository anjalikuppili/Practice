from django.core.management.base import BaseCommand
from add_employee.models import Employee


class Command(BaseCommand):
    help = "Backfill assigned_to FK from employee_assigned_to"

    def normalize(self, name):
        return " ".join(name.strip().lower().split())

    def handle(self, *args, **kwargs):
        updated = 0
        skipped = []

        employees = list(Employee.objects.all())

        for emp in employees:
            if not emp.employee_assigned_to:
                continue

            target = self.normalize(emp.employee_assigned_to)

            match = None
            for trainer in employees:
                db_name = self.normalize(
                    f"{trainer.first_name} {trainer.last_name}"
                )

                if db_name == target:
                    match = trainer
                    break

            if match:
                emp.assigned_to = match
                emp.save(update_fields=["assigned_to"])
                updated += 1
            else:
                skipped.append(emp.employee_assigned_to)

        self.stdout.write(self.style.SUCCESS(f"Updated: {updated}"))
        self.stdout.write(self.style.WARNING(f"Skipped: {set(skipped)}"))