import json
import logging

import urllib2
from urlparse import urljoin

from .logtools import maybe_log_message


def notify_controller_failure(
    alert_url,
    controller_urls,
    logger=None
):
    """
    Sends a failure alert when no controller is available.

    Args:
        controller_urls (list): List of controller URLs.
        logger (Logger, optional): Logger instance.
        alert_url (str, optional): URL to send the alert to.
    """
    try:
        alert_payload = json.dumps({
            'controller_urls': ','.join(controller_urls),
            'resolved': False
        })
        url = urljoin(alert_url, 'api/v1/controller-alert/')
        req = urllib2.Request(
            url=url,
            data=alert_payload,
            headers={'Content-Type': 'application/json'}
        )
        urllib2.urlopen(req, timeout=3)

    except Exception as e:
        maybe_log_message(
            'Failed to submit alert to controller-alert endpoint: %s' % e,
            logger=logger,
            level=logging.WARNING
        )
