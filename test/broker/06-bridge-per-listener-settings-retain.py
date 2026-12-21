#!/usr/bin/env python3

# Are retained messages that arrive over a bridge stored and given to later
# subscribers when per_listener_settings is true? The bridge has no listener,
# so the check_retain_source check used to deny them.

from mosq_test_helper import *

from broker_config import BrokerConfig, ListenerConfig, MQTTBridgeConfig
from mosquitto_broker import MosquittoBroker

mosq_test.require_features(["INC_BRIDGE_SUPPORT"])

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

    if proto_ver == 5:
        opts = mqtt5_opts.MQTT_SUB_OPT_NO_LOCAL | mqtt5_opts.MQTT_SUB_OPT_RETAIN_AS_PUBLISHED
    else:
        opts = 0

    mid = 1
    subscribe_packet = mqtt_packets.gen_subscribe(mid, "remote/#", 1 | opts, proto_ver=proto_ver)
    suback_packet = mqtt_packets.gen_suback(mid, 1, proto_ver=proto_ver)

    remote_publish_packet = mqtt_packets.gen_publish("remote/retained", qos=0, retain=True, payload="message", proto_ver=proto_ver)

    sub1_connect_packet = mqtt_packets.gen_connect("sub1", proto_ver=proto_ver)
    sub2_connect_packet = mqtt_packets.gen_connect("sub2", proto_ver=proto_ver)
    sub_connack_packet = mqtt_packets.gen_connack(rc=0, proto_ver=proto_ver)
    sub_subscribe_packet = mqtt_packets.gen_subscribe(mid, "remote/#", 0, proto_ver=proto_ver)
    sub_suback_packet = mqtt_packets.gen_suback(mid, 0, proto_ver=proto_ver)
    live_publish_packet = mqtt_packets.gen_publish("remote/retained", qos=0, retain=False, payload="message", proto_ver=proto_ver)
    retained_publish_packet = mqtt_packets.gen_publish("remote/retained", qos=0, retain=True, payload="message", proto_ver=proto_ver)

    (port1, port2) = mosq_test.get_port(2)

    ssock = mosq_test.listen_sock(port1)

    broker_config = BrokerConfig(
        per_listener_settings=True,
        listeners = [ ListenerConfig(port=port2, allow_anonymous=True) ],
        bridges = [
            MQTTBridgeConfig(
                connection="bridge_sample",
                address=f"localhost:{port1}",
                topics=["remote/# in 1"],
                notifications=False,
                restart_timeout=5,
                bridge_protocol_version=bridge_protocol,
                bridge_max_topic_alias=0,
            ),
        ],
    )
    broker = MosquittoBroker(config=broker_config)
    with broker:
        (bridge, address) = ssock.accept()
        bridge.settimeout(20)

        mosq_test.expect_packet(bridge, "connect", connect_packet)
        bridge.send(connack_packet)

        mosq_test.expect_packet(bridge, "subscribe", subscribe_packet)
        bridge.send(suback_packet)

        # A live subscriber tells us when the broker has processed the message
        sub1 = mosq_test.do_client_connect(sub1_connect_packet, sub_connack_packet, port=port2)
        mosq_test.do_send_receive(sub1, sub_subscribe_packet, sub_suback_packet, "suback 1")

        bridge.send(remote_publish_packet)
        mosq_test.expect_packet(sub1, "publish 1", live_publish_packet)
        sub1.close()

        # A later subscriber must get the retained message
        sub2 = mosq_test.do_client_connect(sub2_connect_packet, sub_connack_packet, port=port2)
        mosq_test.do_send_receive(sub2, sub_subscribe_packet, sub_suback_packet, "suback 2")
        mosq_test.expect_packet(sub2, "retained publish", retained_publish_packet)
        sub2.close()

        bridge.close()
    ssock.close()

do_test(proto_ver=4)
do_test(proto_ver=5)
