"""Configure keepalive on a newly created auditor client before any request."""
import socket


def configure_auditor_keepalive(client):
    session = client._endpoint.http_session
    options = session._socket_options
    manager = session._manager
    if (not isinstance(options, list)
            or manager.connection_pool_kw.get('socket_options') is not options
            or session._proxy_managers or manager.pools):
        raise RuntimeError('AUDITOR_KEEPALIVE_REQUIRES_UNUSED_SUPPORTED_CLIENT')
    idle_option = getattr(socket, 'TCP_KEEPIDLE', None)
    if idle_option is None:
        idle_option = getattr(socket, 'TCP_KEEPALIVE', None)
    interval_option = getattr(socket, 'TCP_KEEPINTVL', None)
    count_option = getattr(socket, 'TCP_KEEPCNT', None)
    if None in (idle_option, interval_option, count_option):
        raise RuntimeError('AUDITOR_KEEPALIVE_SOCKET_OPTIONS_UNSUPPORTED')
    settings = [(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1),
                (socket.IPPROTO_TCP, idle_option, 30),
                (socket.IPPROTO_TCP, interval_option, 10),
                (socket.IPPROTO_TCP, count_option, 5)]
    for level, option, value in settings:
        options[:] = [row for row in options if row[:2] != (level, option)]
        options.append((level, option, value))
    return client
