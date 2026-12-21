#!/usr/bin/env python3

# Test whether a listener can use an encrypted private key with
# keyfile_password_file, with and without a trailing line ending.

from mosq_test_helper import *

from broker_config import BrokerConfig, ListenerConfig
from mosquitto_broker import MosquittoBroker

mosq_test.require_features(["WITH_TLS"])

def do_test(password_line):
    connect_packet = mqtt_packets.gen_connect("keyfile-password-test")
    connack_packet = mqtt_packets.gen_connack(rc=0)

    password_file = Path(os.path.basename(__file__).replace('.py', '.pwfile')).resolve()
    with open(os.open(password_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        f.write(password_line)

    port1 = mosq_test.get_port()
    broker_config = BrokerConfig(
        listeners = [
            ListenerConfig(
                port=port1,
                cafile=ssl_dir/'all-ca.crt',
                certfile=ssl_dir/'server.crt',
                keyfile=ssl_dir/'server-encrypted.key',
                keyfile_password_file=password_file,
            )
        ],
        allow_anonymous=True,
    )
    try:
        broker = MosquittoBroker(config=broker_config)
        with broker:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            context = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=f"{ssl_dir}/test-root-ca.crt")
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            ssock = context.wrap_socket(sock, server_hostname="localhost")
            ssock.settimeout(20)
            ssock.connect(("localhost", port1))

            mosq_test.do_send_receive(ssock, connect_packet, connack_packet, "connack")
            ssock.close()
    finally:
        password_file.unlink(missing_ok=True)

do_test("password\n")
do_test("password\r\n")
do_test("password")
