from datetime import datetime

from django.test import TestCase
from django.urls import reverse

from hub.models import ExtraUserDetail
from kobo.apps.kobo_auth.shortcuts import User
from kpi.constants import PERM_ADD_ASSET


class BasicAccountAdminTestCase(TestCase):
    """
    The "Basic account" checkbox on the user change page.
    """

    fixtures = ['test_data']

    def setUp(self):
        self.admin_user = User.objects.get(username='adminuser')
        self.client.force_login(self.admin_user)
        self.user = User.objects.create_user(username='alice', password='alice')
        self.change_url = reverse('admin:kobo_auth_user_change', args=[self.user.pk])

    def test_checkbox_is_on_the_change_page(self):
        response = self.client.get(self.change_url)

        assert response.status_code == 200
        assert b'Account restrictions' in response.content
        assert b'extra_details-0-basic_account' in response.content

    def test_checkbox_is_not_on_the_add_page(self):
        response = self.client.get(reverse('admin:kobo_auth_user_add'))

        assert response.status_code == 200
        assert b'basic_account' not in response.content

    def test_ticking_and_unticking_from_the_admin(self):
        response = self._save_change_form(basic_account=True)

        assert response.status_code == 302, self._form_errors(response)
        user = User.objects.get(pk=self.user.pk)
        assert user.extra_details.basic_account
        assert not user.has_perm(f'kpi.{PERM_ADD_ASSET}')

        response = self._save_change_form(basic_account=False)

        assert response.status_code == 302, self._form_errors(response)
        user = User.objects.get(pk=self.user.pk)
        assert not user.extra_details.basic_account
        assert user.has_perm(f'kpi.{PERM_ADD_ASSET}')

    def test_changelist_filter(self):
        extra_details = ExtraUserDetail.objects.get(user=self.user)
        extra_details.basic_account = True
        extra_details.save()

        response = self.client.get(
            reverse('admin:kobo_auth_user_changelist'),
            {'extra_details__basic_account__exact': '1'},
        )

        assert response.status_code == 200
        usernames = [u.username for u in response.context['cl'].result_list]
        assert usernames == ['alice']

    def _save_change_form(self, basic_account: bool):
        """
        Post the change form back as the page renders it, with only the
        "Basic account" checkbox changed.
        """

        response = self.client.get(self.change_url)
        data = {}
        admin_form = response.context['adminform'].form
        for name, field in admin_form.fields.items():
            value = admin_form.initial.get(name, field.initial)
            if value is None or field.disabled:
                continue
            if isinstance(value, (list, tuple)):
                data[name] = [getattr(v, 'pk', v) for v in value]
            elif hasattr(value, 'all'):
                data[name] = [obj.pk for obj in value.all()]
            elif isinstance(value, bool):
                if value:
                    data[name] = 'on'
            elif isinstance(value, datetime):
                # `SplitDateTimeWidget`
                data[f'{name}_0'] = value.strftime('%Y-%m-%d')
                data[f'{name}_1'] = value.strftime('%H:%M:%S')
            else:
                data[name] = getattr(value, 'pk', value)
        for inline_formset in response.context['inline_admin_formsets']:
            formset = inline_formset.formset
            for key, value in formset.management_form.initial.items():
                data[f'{formset.prefix}-{key}'] = value
            for form in formset.forms:
                for name, field in form.fields.items():
                    value = form.initial.get(name, field.initial)
                    if name == 'basic_account':
                        value = basic_account
                    if isinstance(value, bool):
                        if value:
                            data[form.add_prefix(name)] = 'on'
                    elif value is not None:
                        data[form.add_prefix(name)] = getattr(value, 'pk', value)
        return self.client.post(self.change_url, data)

    @staticmethod
    def _form_errors(response):
        if not getattr(response, 'context', None):
            return ''
        errors = [response.context['adminform'].form.errors]
        for inline_formset in response.context['inline_admin_formsets']:
            errors.append(inline_formset.formset.errors)
        return errors
