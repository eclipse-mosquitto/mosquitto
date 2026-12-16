#!/usr/bin/env python3

# Test whether a bridge can use an encrypted client key with
# bridge_keyfile_password_file.

from mosq_test_helper import *

from broker_config import BrokerConfig, ListenerConfig, MQTTBridgeConfig
from mosquitto_broker import MosquittoBroker

mosq_test.require_features(["INC_BRIDGE_SUPPORT", "WITH_TLS"])

source_dir = Path(__file__).resolve().parent
ssl_dir = source_dir.parent / "ssl"

(port1, port2) = mosq_test.get_port(2)

client_id = socket.gethostname()+".bridge_test"
connect_packet = mqtt_packets.gen_connect(client_id, clean_session=False, proto_ver=128+4)

password_file = Path(os.path.basename(__file__).replace('.py', '.pwfile')).resolve()
with open(os.open(password_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
    f.write("password\n")

# The remote end requires a client certificate, so the connect packet only
# arrives if the bridge could load its encrypted key.
ssock = mosq_test.listen_sock(port1, f"{ssl_dir}/all-ca.crt", f"{ssl_dir}/server.crt", f"{ssl_dir}/server.key", cert_required=True)

broker_config = BrokerConfig(
    listeners = [ListenerConfig(port=port2)],
    bridges = [MQTTBridgeConfig(
        connection="bridge_test",
        address=f"127.0.0.1:{port1}",
        topics=["bridge/# both 0"],
        notifications=False,
        restart_timeout=2,
        bridge_cafile=ssl_dir/'all-ca.crt',
        bridge_certfile=ssl_dir/'client-encrypted.crt',
        bridge_keyfile=ssl_dir/'client-encrypted.key',
        bridge_keyfile_password_file=password_file,
        bridge_insecure=True,
    )],
    allow_anonymous=True,
)
try:
    broker = MosquittoBroker(config=broker_config)
    with broker:
        (bridge, address) = ssock.accept()
        bridge.settimeout(20)
        mosq_test.expect_packet(bridge, "connect", connect_packet)
        bridge.close()
        ssock.close()
finally:
    password_file.unlink(missing_ok=True)
