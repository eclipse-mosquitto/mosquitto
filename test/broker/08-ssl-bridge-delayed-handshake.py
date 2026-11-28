#!/usr/bin/env python3
# A bridge must sleep while awaiting TLS input, then resume its MQTT connection.
from mosq_test_helper import *
from broker_config import BrokerConfig, ListenerConfig, MQTTBridgeConfig

mosq_test.require_features(['INC_BRIDGE_SUPPORT', 'WITH_TLS'])
port1, port2 = mosq_test.get_port(2)
with mosq_test.listen_sock(port1) as listener:
    config = BrokerConfig(
        listeners=[ListenerConfig(port=port2)],
        allow_anonymous=True,
        bridges=[
            MQTTBridgeConfig(
                connection='delayed',
                address=f'127.0.0.1:{port1}',
                remote_clientid='delayed',
                topics=['delayed/# in 0'],
                notifications=False,
                bridge_cafile=ssl_dir / 'all-ca.crt',
                bridge_insecure=True,
                try_private=False,
            )
        ],
    )
    with MosquittoBroker(config=config) as broker:
        conn, _ = listener.accept()
        with conn:
            conn.settimeout(5)
            assert conn.recv(1, socket.MSG_PEEK), 'expected TLS ClientHello'

            # Linux CPU accounting makes the busy-loop regression observable.
            def cpu_time():
                fields = (
                    Path(f'/proc/{broker.process.pid}/stat').read_text().rsplit(')', 1)[1].split()
                )
                return (int(fields[11]) + int(fields[12])) / os.sysconf('SC_CLK_TCK')

            if sys.platform.startswith('linux'):
                start = cpu_time()
                time.sleep(1)
                used = cpu_time() - start
                print(f'CPU seconds during a one-second stalled handshake: {used:.3f}')
                assert used < 0.5, f'TLS bridge busy-looped: {used:.3f} CPU seconds'
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(ssl_dir / 'server-san.crt', ssl_dir / 'server-san.key')
            with context.wrap_socket(conn, server_side=True) as tls:
                mosq_test.expect_packet(
                    tls, 'resumed connect', mqtt_packets.gen_connect('delayed', clean_session=False)
                )
                tls.sendall(mqtt_packets.gen_connack(rc=0))
                mosq_test.expect_packet(
                    tls, 'subscription', mqtt_packets.gen_subscribe(1, 'delayed/#', 0)
                )
                tls.sendall(mqtt_packets.gen_suback(1, 0))
