import datetime

from agents_infra.agents.smtp.smtp import SMTPAgent
from agents_infra.utils.communication import AgentCommunicator

if __name__ == '__main__':
    # Instantiate and configure the agent
    agent = SMTPAgent()
    agent.config.port = 25
    agent.config.api_prefix = 'api/v1/'
    agent.hostname = 'smtp-agent01'
    agent.os_type = 'linux'
    agent.ip = '192.168.56.11'
    agent.uptime = 123456
    agent.timestamp = datetime.datetime.now()
    agent.controller_urls = [
        'http://10.0.2.2:8001/',
        'http://10.0.2.2:8008/',
        'http://10.0.2.2:8080/'
    ]
    agent.config.notification_url = 'http://10.0.2.2:8002/'
    agent.config.current_controller = agent.controller_urls[0]

    # Setup logging
    agent.setup_logging()

    # Collect metadata
    agent.collect_server_metadata()

    # Initialize communicator
    agent_communicator = AgentCommunicator(
        server_name='smtp_agent1',
        post_data_fn=agent.post_data,
        controller_urls=agent.controller_urls,
    )
    # Post status data to controller
    endpoint = 'server/status/'
    response = agent_communicator.post_data_with_auth(
        endpoint=endpoint,
        payload=agent.status_to_dict(),
        timeout=10,
        max_retries=3
    )
