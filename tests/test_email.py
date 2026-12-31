"""
Tests for the content of an email

The apps and models around this service are stand-ins. Django renders the real
template.
"""

import importlib.util
import pathlib
import sys
import types
import unittest
from unittest import mock

import django
from django.conf import settings

APP = pathlib.Path(__file__).resolve().parent.parent

if not settings.configured:
    settings.configure(
        TEMPLATES=[{
            'BACKEND': 'django.template.backends.django.DjangoTemplates',
            'DIRS': [APP / 'templates'],
        }],
        EMAIL_HOST_USER='noreply@example.com',
        SITE=types.SimpleNamespace(
            nomenclature=types.SimpleNamespace(verbose_name='Channel i'),
        ),
    )
    django.setup()


class EmailTestCase(unittest.TestCase):

    def setUp(self):
        self.person = type('Person', (), {'objects': mock.Mock()})
        self.person.objects.get.return_value.full_name = 'A Sender'
        self.queue_push = mock.Mock()
        self.groups = mock.Mock()
        group = self.groups.objects.first.return_value
        group.name = 'Information Management Group'
        contact = group.contact_information.get.return_value
        contact.institute_webmail_address = 'group@example.com'
        contact.primary_phone_number = '01332-000-000'
        self.social = group.social_information.first
        self.social.return_value.links.values_list.return_value = [
            ('ins', 'https://example.com/ins'),
            ('git', 'https://example.com/git'),
            ('fac', 'https://example.com/fac'),
        ]

        stubs = {
            'swapper': {'load_model': lambda *args: self.person},
            'categories': {},
            'categories.redisdb': {'Subscription': mock.Mock()},
            'maintainer_site': {},
            'maintainer_site.models': {},
            'maintainer_site.models.maintainer_group': {
                'MaintainerGroup': self.groups,
            },
            'emails.utils.get_people_contact': {'get_people_contact': None},
            'emails.tasks.push_email': {'queue_push': self.queue_push},
        }
        modules = {}
        for name, attributes in stubs.items():
            modules[name] = types.ModuleType(name)
            vars(modules[name]).update(attributes)
        spec = importlib.util.spec_from_file_location(
            'emails', APP / '__init__.py',
            submodule_search_locations=[str(APP)],
        )
        modules['emails'] = importlib.util.module_from_spec(spec)
        patcher = mock.patch.dict(sys.modules, modules)
        patcher.start()
        self.addCleanup(patcher.stop)

        from emails.actions import email_push
        self.email_push = email_push

    def send(self, subject='Subject', body='<p>Hello</p>', **kwargs):
        """
        Send an email to one address and return its HTML
        """

        self.email_push(
            subject, body, None, has_custom_user_target=True,
            email_ids=['reader@example.com'], **kwargs,
        )
        return self.queue_push.delay.call_args.args[1]

    def test_words_of_the_notice_are_kept(self):
        words = 'Time table, Body, Sender, Subject and TargetURL'

        html = self.send(words, f'<p>{words}</p>', by=1)

        self.assertIn(f'>{words}</h1>', html)
        self.assertIn(f'<p>{words}</p>', html)

    def test_the_subject_is_text_and_the_body_is_html(self):
        html = self.send('<i>R&D</i>', '<p><b>Hello</b></p>')

        self.assertIn('&lt;i&gt;R&amp;D&lt;/i&gt;</h1>', html)
        self.assertIn('<p><b>Hello</b></p>', html)

    def test_the_sender_and_the_button_are_optional(self):
        html = self.send()
        self.assertNotIn('Posted by', html)
        self.assertNotIn('href=""', html)

        html = self.send(
            by=1, target_app_name='Noticeboard',
            target_app_url='https://example.com/notice/8',
        )
        self.assertIn('Posted by <b>A Sender</b>', html)
        self.assertRegex(
            html,
            r'href="https://example.com/notice/8"[^>]*>Open in Noticeboard<',
        )

    def test_the_footer_shows_the_saved_contacts_without_a_phone(self):
        html = self.send()

        self.assertIn('href="mailto:group@example.com"', html)
        self.assertLess(html.index('/fac'), html.index('/ins'))
        self.assertNotIn('Medium', html)
        self.assertNotIn('01332', html)

    def test_the_footer_works_without_social_links(self):
        self.social.return_value = None

        self.assertIn('group@example.com', self.send())

    def test_nothing_is_sent_without_a_maintainer_group(self):
        self.groups.objects.first.return_value = None

        self.email_push(
            'Subject', 'Body', None, has_custom_user_target=True,
            email_ids=['reader@example.com'],
        )

        self.queue_push.delay.assert_not_called()

    def test_a_request_without_a_subject_or_body_is_rejected(self):
        sys.modules['emails.permissions'] = mock.Mock()
        sys.modules['emails.views.subscription'] = mock.Mock()
        from emails.views.send_email import SendEmail

        view = SendEmail()
        for data in ({'subject': 'Subject'}, {'body': 'Body'}):
            with self.subTest(data):
                view.request = types.SimpleNamespace(
                    category=mock.Mock(),
                    data={'email_ids': ['reader@example.com'], **data},
                )
                self.assertEqual(view.post(view.request).status_code, 400)
        self.queue_push.delay.assert_not_called()


if __name__ == '__main__':
    unittest.main()
