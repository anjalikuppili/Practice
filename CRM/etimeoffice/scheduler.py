from apscheduler.schedulers.background import BackgroundScheduler

scheduler = BackgroundScheduler()



from datetime import datetime
from django.core.mail import send_mail
from django.conf import settings

from etimeoffice.context_processors import inout_punch_context


def check_late_employees():

    context = inout_punch_context(request=None)

    data = context.get("InOutPunchData", [])

    for record in data:

        intime = record.get("INTime")
        name = record.get("Name")
        empcode = record.get("Empcode")

        if not intime or intime == "--:--":
            continue

        try:
            intime_obj = datetime.strptime(intime, "%H:%M").time()
            late_time = datetime.strptime("09:30", "%H:%M").time()

            if intime_obj > late_time:

                print(f"{name} is late")

                # SEND MAIL HERE
                send_mail(
                    subject="Late Login Alert",
                    message=f"{name} ({empcode}) logged in late at {intime}",
                    from_email=settings.EMAIL_HOST_USER,
                    recipient_list=["hr@gmail.com"],
                    fail_silently=False,
                )

        except Exception as e:
            print("Time Parse Error:", e)

def start():

    scheduler.add_job(
        check_late_employees,
        trigger='cron',
        hour=9,
        minute=30
    )

    scheduler.start()