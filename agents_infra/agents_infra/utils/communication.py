import logging
import threading

from ..exceptions import AuthenticationError
from ..utils.network import find_first_healthy_url, ping_url
from ..utils.timestamp import get_current_time
from .alerts import notify_controller_failure
from .logtools import maybe_log_message
from .token_manager import TokenManager


class AgentCommunicator(object):
    """
    Combines token authentication and controller failover logic.
    """

    def __init__(
            self,
            server_name,
            post_data_fn,
            controller_urls,
            logger=None,
            revert_interval=900
    ):
        self.server_name = server_name
        self.post_data_fn = post_data_fn
        self.controller_urls = controller_urls or []
        self.revert_interval = revert_interval
        self.last_success_time = get_current_time()
        self.controller_lock = threading.Lock()

        healthy_controller = find_first_healthy_url(
            urls=self.controller_urls,
            api_key=None,
            logger=self.logger or logging.getLogger('agent-communication')
        )

        self.current_controller = healthy_controller or (
            self.controller_urls[0] if self.controller_urls else None
        )

        if hasattr(self.post_data_fn.__self__, 'config'):
            (self.post_data_fn.__self__.
             config).current_controller = self.current_controller

        # Now safe to initialize TokenManager
        try:
            self.token_manager = TokenManager(
                server_name=server_name,
                post_data_fn=post_data_fn,
                logger=self.logger
            )
        except Exception as e:
            maybe_log_message(
                'Failed to initialize TokenManager: %s' % e,
                logger=self.logger,
                level=logging.ERROR
            )
            self.token_manager = None

        if hasattr(self.post_data_fn.__self__.config, 'notification_url'):
            self.alert_url = self.post_data_fn.__self__.config.notification_url
        else:
            self.alert_url = None

    @property
    def logger(self):
        """
        Returns a logger named after the agent config or falls back
        to 'agent-communication'.
        """
        name = 'agent-communication'
        if hasattr(self.post_data_fn.__self__.config, 'name'):
            name = self.post_data_fn.__self__.config.name
        return logging.getLogger(name)

    def _switch_controller(self, new_url):
        old_url = self.current_controller
        self.current_controller = new_url
        self.last_success_time = get_current_time()
        maybe_log_message(
            'Switched controller: %s -> %s' % (old_url, new_url),
            logger=self.logger,
            level=logging.INFO
        )

    def _get_higher_priority_urls(self):
        index = self.controller_urls.index(self.current_controller)
        return self.controller_urls[:index]

    def _get_lower_priority_urls(self):
        index = self.controller_urls.index(self.current_controller)
        return self.controller_urls[index + 1:]

    def ensure_active_controller(self, api_key=None):
        self.controller_lock.acquire()
        try:
            self.current_controller = self._attempt_revert_to_primary(api_key)
            current = self.current_controller
        finally:
            self.controller_lock.release()

        try:
            if ping_url(current, api_key=api_key, logger=self.logger):
                return current
        except Exception as e:
            maybe_log_message(
                'Ping failed for controller %s: %s' % (current, e),
                logger=self.logger
            )

        healthy = find_first_healthy_url(
            urls=self._get_lower_priority_urls(),
            api_key=api_key,
            logger=self.logger
        )
        if healthy:
            self.controller_lock.acquire()
            try:
                self._switch_controller(healthy)
            finally:
                self.controller_lock.release()
            return healthy

        maybe_log_message(
            'All controller health checks failed.',
            logger=self.logger,
            level=logging.WARNING
        )
        return None

    def _attempt_revert_to_primary(self, api_key):
        if not self.controller_urls:
            maybe_log_message(
                'No controllers configured.',
                logger=self.logger
            )
            return None

        if self.current_controller == self.controller_urls[0]:
            return self.current_controller

        if (
            get_current_time() - self.last_success_time
        ) < self.revert_interval:
            return self.current_controller

        higher_priority = self._get_higher_priority_urls()
        healthy = find_first_healthy_url(
            urls=higher_priority,
            api_key=api_key,
            logger=self.logger
        )
        if healthy:
            self._switch_controller(healthy)
        return self.current_controller

    def post_data_with_auth(self, endpoint, payload, **kwargs):
        """
        Uses TokenManager to authenticate request to current controller.
        Ensures a healthy controller before posting.
        """
        if not self.token_manager:
            raise Exception('TokenManager is not initialized')

        # Ensure we have a working controller
        controller_url = self.ensure_active_controller(api_key=None)
        if controller_url is None:
            self.logger.error('No healthy controller available.')

            # Use utility to send alert
            notify_controller_failure(
                alert_url=self.alert_url,
                controller_urls=self.controller_urls,
                logger=self.logger
            )

            return None

        try:
            token = self.token_manager.get_valid_token()
        except Exception as e:
            raise AuthenticationError(
                message='Failed to retrieve token: %s' % e,
                server_name=self.server_name
            )

        if not token:
            raise AuthenticationError(
                message='No valid token retrieved.',
                server_name=self.server_name
            )

        try:
            return self.post_data_fn(
                url=endpoint,
                payload=payload,
                to_controller=True,
                api_key=token,
                **kwargs
            )
        except Exception as e:
            maybe_log_message(
                'Failed post_data_fn call: %s' % e,
                logger=self.logger,
                level=logging.ERROR
            )
            raise
