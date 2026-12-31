from django.template.loader import render_to_string

from maintainer_site.models.maintainer_group import MaintainerGroup

SOCIAL_SITES = {'fac': 'Facebook', 'med': 'Medium', 'ins': 'Instagram'}


def get_html_content(**context):
    """
    Render an email, with the contact details of the maintainers in its footer
    :param context: the values that `emails/email.html` shows
    :return: the HTML of the email, or None if there is no maintainer group
    """

    maintainer = MaintainerGroup.objects.first()
    if maintainer is None:
        print('Maintainer Group is not present')
        return None

    contact = maintainer.contact_information.get()
    social = maintainer.social_information.first()
    urls = dict(social.links.values_list('site', 'url')) if social else {}
    return render_to_string('emails/email.html', {
        **context,
        'maintainers': maintainer.name,
        'contact_email': contact.institute_webmail_address,
        'social_links': [
            (name, urls[site])
            for site, name in SOCIAL_SITES.items() if site in urls
        ],
    })
