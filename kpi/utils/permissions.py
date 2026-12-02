from django.conf import settings
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ObjectDoesNotExist
from django.db.models import Q

"""
`import`s inside functions are there to avoid circular dependencies. They
shouldn't incur a penalty:

    [T]he VM maintains a list of modules that have already been imported, and
    any subsequent attempts to import that module result in a quick dict lookup
    in sys.modules and nothing else. (https://stackoverflow.com/a/4177780)
"""


def get_basic_account_denied_message() -> str:
    """
    Message returned to a "Basic account" that tries to create an asset.
    """

    from django.utils.translation import gettext as t

    return t(
        'Your account cannot create new projects or library items.'
        ' Ask an administrator, or ask to be shared an existing project.'
    )


def grant_default_model_level_perms(user):
    """
    Gives `user` unrestricted model-level access to Assets.
    Without this, actions on individual instances are immediately denied and
    object-level permissions are never considered.
    """
    from kpi.models import Asset

    grant_all_model_level_perms(user, models_or_content_types=[Asset])
    if is_basic_account(user):
        revoke_asset_creation_perm(user)


def grant_all_model_level_perms(
        user, models_or_content_types, permissions_manager=Permission.objects,
        content_type_manager=ContentType.objects):
    """
    Utility function that gives `user` unrestricted model-level access
    to everything listed in `models_or_content_types`. Without this, actions on
    individual instances are immediately denied and object-level permissions
    are never considered.

    Args:
        user (instance of User model)
        models_or_content_types (django.db.models.Model,
            django.contrib.contenttypes.models.ContentType, or iterable of
            either)
        permissions_manager (django.db.models.Manager)
        content_type_manager (django.db.models.Manager)
    """
    from kpi.utils.object_permission import perm_parse

    try:
        iter(models_or_content_types)
    except TypeError:
        # models_or_content_types is a single item, not an iterable
        models_or_content_types = [models_or_content_types]

    content_types = []
    for item in models_or_content_types:
        if isinstance(item, content_type_manager.model):
            content_types.append(item)
        else:
            content_types.append(content_type_manager.get_for_model(item))

    permissions_to_assign = permissions_manager.filter(
        content_type__in=content_types)

    if content_types and not permissions_to_assign.exists():
        raise Exception('No permissions found! You may need to migrate your '
                        'database. Searched for content types {}.'.format(
                            content_types))

    if user.pk == settings.ANONYMOUS_USER_ID:
        # The user is anonymous, so pare down the permissions to only those
        # that the configuration allows for anonymous users
        q_query = Q()
        for allowed_permission in settings.ALLOWED_ANONYMOUS_PERMISSIONS:
            app_label, codename = perm_parse(allowed_permission)
            q_query |= Q(content_type__app_label=app_label, codename=codename)
        permissions_to_assign = permissions_to_assign.filter(q_query)

    user.user_permissions.add(*permissions_to_assign)


def is_basic_account(user) -> bool:
    """
    Return whether `user` is flagged as a "Basic account", i.e. is not allowed
    to create new assets (projects or library items).
    """

    if is_user_anonymous(user):
        return False
    try:
        return user.extra_details.basic_account
    except ObjectDoesNotExist:
        return False


def is_user_anonymous(user):
    return user.is_anonymous or user.pk == settings.ANONYMOUS_USER_ID


def raise_if_cannot_create_assets(user):
    """
    Raise `PermissionDenied` when `user` may not create new assets. Basic
    accounts get a message that says why.
    """

    from rest_framework.exceptions import PermissionDenied

    if user_can_create_assets(user):
        return
    if is_basic_account(user):
        raise PermissionDenied(get_basic_account_denied_message())
    raise PermissionDenied()


def restore_asset_creation_perm(user):
    """
    Give back the model-level `kpi.add_asset` permission to `user`.
    """

    user.user_permissions.add(_get_add_asset_permission())
    _clear_perm_cache(user)


def revoke_asset_creation_perm(user):
    """
    Remove the model-level `kpi.add_asset` permission from `user`. Object-level
    permissions on existing assets are left untouched.
    """

    user.user_permissions.remove(_get_add_asset_permission())
    _clear_perm_cache(user)


def user_can_create_assets(user) -> bool:
    """
    Return whether `user` may create a new asset (project, template, block,
    question or collection), whatever the way: blank, clone or import.
    """

    from kpi.constants import PERM_ADD_ASSET

    if is_user_anonymous(user) or not user.is_active or is_basic_account(user):
        return False
    if user.is_superuser:
        return True
    # Same answer as `user.has_perm('kpi.add_asset')` in one query, instead of
    # loading every permission of the user (it is called on each `/me` request)
    return Permission.objects.filter(
        Q(user=user) | Q(group__user=user),
        content_type__app_label='kpi',
        codename=PERM_ADD_ASSET,
    ).exists()


def _clear_perm_cache(user):
    """
    Drop the permission caches that Django and `kpi.backends.ModelBackend` keep
    on the user instance, so that `has_perm()` sees the change at once.
    """

    for attr in list(vars(user)):
        if attr in ('_user_perm_cache', '_group_perm_cache') or attr.startswith(
            '_perm_cache'
        ):
            delattr(user, attr)


def _get_add_asset_permission():
    from kpi.constants import PERM_ADD_ASSET
    from kpi.models import Asset

    return Permission.objects.get(
        content_type=ContentType.objects.get_for_model(Asset),
        codename=PERM_ADD_ASSET,
    )
