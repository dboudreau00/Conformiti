"""``changepassword`` that ends the account's sessions and leaves an audit entry, as every other way of setting a
password does. Found instead of Django's command because accounts precedes django.contrib.auth in INSTALLED_APPS."""
from django.contrib.auth import get_user_model
from django.contrib.auth.management.commands import changepassword as stock

from accounts import tenancy
from accounts.session_views import end_all_sessions
from audit.events import record_auth_event
from notifications.wording import count_of


class Command(stock.Command):
    def handle(self, *args, **options):
        result = super().handle(*args, **options)
        User = get_user_model()
        username = options["username"] or stock.getpass.getuser()
        with tenancy.unscoped():
            user = User._default_manager.using(options["database"]).filter(**{User.USERNAME_FIELD: username}).first()
            if user is not None:
                revoked = end_all_sessions(user)
                record_auth_event(None, user, "password",
                                  f"password set from the command line; {count_of(revoked, 'refresh token')} revoked "
                                  f"and issued access tokens refused")
        return result
