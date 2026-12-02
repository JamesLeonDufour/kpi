from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from kpi.utils.permissions import (
    restore_asset_creation_perm,
    revoke_asset_creation_perm,
)
from .models import ExtraUserDetail


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_extra_user_details(sender, instance, created, **kwargs):
    if created:
        ExtraUserDetail.objects.get_or_create(user=instance)


@receiver(post_save, sender=ExtraUserDetail)
def sync_basic_account_permissions(sender, instance, created, raw, **kwargs):
    """
    Keep the model-level `kpi.add_asset` permission in line with the
    "Basic account" flag: removed when the flag is ticked, given back when it
    is unticked.
    """

    if raw:
        return

    toggled = instance.basic_account != instance._initial_basic_account
    if not toggled and not (created and instance.basic_account):
        return

    if instance.basic_account:
        revoke_asset_creation_perm(instance.user)
    else:
        restore_asset_creation_perm(instance.user)
