#!/usr/bin/env python3

# Is max_queued_messages applied to QoS 0 messages for an out bridge that has
# connected its socket but has not yet received a CONNACK? Before the fix,
# every message was kept until the bridge became active, so memory grew
# without limit when the remote never answered. See issue #3296.

from mosq_test_helper import *

from broker_config import BrokerConfig, ListenerConfig, MQTTBridgeConfig
from mosquitto_broker import MosquittoBroker

mosq_test.require_features(["INC_BRIDGE_SUPPORT"])

MAX_QUEUED = 10
PUBLISH_COUNT = 50

def do_test(proto_ver):
    if proto_ver == 4:
        bridge_protocol = "mqttv311"
        proto_ver_connect = 128+4
    else:
        bridge_protocol = "mqttv50"
        proto_ver_connect = 5

    client_id = socket.gethostname()+".bridge_sample"
    connect_packet = mqtt_packets.gen_connect(client_id, clean_session=False, proto_ver=proto_ver_connect)
    connack_packet = mqtt_packets.gen_connack(rc=0, proto_ver=proto_ver)

    helper_connect_packet = mqtt_packets.gen_connect("helper", clean_session=True, proto_ver=proto_ver)
    helper_connack_packet = mqtt_packets.gen_connack(rc=0, proto_ver=proto_ver)

    (port1, port2) = mosq_test.get_port(2)

    ssock = mosq_test.listen_sock(port1)

    broker_config = BrokerConfig(
        listeners = [ ListenerConfig(port=port2) ],
        bridges = [
            MQTTBridgeConfig(
                connection="bridge_sample",
                address=f"localhost:{port1}",
                topics=["bridge/# out 0"],
                notifications=False,
                restart_timeout=5,
                bridge_protocol_version=bridge_protocol,
                bridge_max_topic_alias=0,
                bridge_attempt_unsubscribe=False,
            ),
        ],
        allow_anonymous=True,
        max_queued_messages=MAX_QUEUED,
    )
    broker = MosquittoBroker(config=broker_config)
    with broker:
        (bridge, address) = ssock.accept()
        bridge.settimeout(20)

        # Read the CONNECT but do not answer yet, so the bridge is connected
        # but not active.
        mosq_test.expect_packet(bridge, "connect", connect_packet)

        helper = mosq_test.do_client_connect(helper_connect_packet, helper_connack_packet, port=port2)
        for i in range(PUBLISH_COUNT):
            publish_packet = mqtt_packets.gen_publish("bridge/queue/test", qos=0, payload=f"message {i}", proto_ver=proto_ver)
            helper.send(publish_packet)
        # Make sure the broker has handled all of the publishes.
        mosq_test.do_ping(helper)

        # Now let the bridge become active. Only MAX_QUEUED messages should
        # have been kept for it.
        bridge.send(connack_packet)
        for i in range(MAX_QUEUED):
            publish_packet = mqtt_packets.gen_publish("bridge/queue/test", qos=0, payload=f"message {i}", proto_ver=proto_ver)
            mosq_test.expect_packet(bridge, f"publish {i}", publish_packet)

        # The next message must be a new one, not one that should have been
        # dropped.
        publish_packet = mqtt_packets.gen_publish("bridge/queue/test", qos=0, payload="after connack", proto_ver=proto_ver)
        helper.send(publish_packet)
        mosq_test.do_ping(helper)
        mosq_test.expect_packet(bridge, "publish after connack", publish_packet)

        helper.close()
        bridge.close()
    ssock.close()

do_test(proto_ver=4)
do_test(proto_ver=5)
