#!/usr/bin/env python3

# Test whether the CONNECT properties are available in MOSQ_EVT_BASIC_AUTH

from mosq_test_helper import *

from broker_config import BrokerConfig, ListenerConfig, PluginConfig
from mosquitto_broker import MosquittoBroker


def do_test(proto_ver, properties, allowed):
    connect_packet = mqtt_packets.gen_connect("connect-properties", proto_ver=proto_ver, properties=properties)
    if allowed:
        connack_packet = mqtt_packets.gen_connack(rc=0, proto_ver=proto_ver)
    elif proto_ver == 5:
        connack_packet = mqtt_packets.gen_connack(rc=mqtt5_rc.NOT_AUTHORIZED, proto_ver=5, property_helper=False)
    else:
        connack_packet = mqtt_packets.gen_connack(rc=5, proto_ver=proto_ver)

    port = mosq_test.get_port()
    broker_config = BrokerConfig(
        listeners = [ ListenerConfig(port=port) ],
        plugins = [ PluginConfig(path=mosq_paths.test_plugin('auth_plugin_connect_properties')) ],
    )
    with MosquittoBroker(config=broker_config):
        sock = mosq_test.do_client_connect(connect_packet, connack_packet, port=port)
        if allowed:
            mosq_test.do_ping(sock)
        sock.close()


def user_property(name, value):
    return mqtt5_props.gen_string_pair_prop(mqtt5_props.USER_PROPERTY, name, value)


do_test(5, user_property("token", "secret"), True)
do_test(5, user_property("other", "value") + user_property("token", "secret"), True)
do_test(5, user_property("token", "wrong"), False)
do_test(5, b"", False)
do_test(4, b"", False)
