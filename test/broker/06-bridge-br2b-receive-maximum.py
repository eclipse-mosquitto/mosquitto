#!/usr/bin/env python3

# Does a bridge with notification manage receive-maximum?

from mosq_test_helper import *

from broker_config import BrokerConfig, ListenerConfig, MQTTBridgeConfig
from mosquitto_broker import MosquittoBroker

mosq_test.require_features(["INC_BRIDGE_SUPPORT"])

def do_test():
    receive_maximum = 2

    client_id = socket.gethostname()+".bridge_sample"
    properties = mqtt5_props.gen_uint16_prop(mqtt5_props.TOPIC_ALIAS_MAXIMUM, 10)
    properties += mqtt5_props.gen_uint16_prop(mqtt5_props.RECEIVE_MAXIMUM, 20)

    connect_packet = mqtt_packets.gen_connect(client_id, clean_session=False, proto_ver=5, properties=properties, will_topic=f"$SYS/broker/connection/{client_id}/state", will_payload=b"0", will_qos=1, will_retain=True)
    properties = mqtt5_props.gen_uint16_prop(mqtt5_props.RECEIVE_MAXIMUM, receive_maximum)
    connack_packet = mqtt_packets.gen_connack(rc=0, proto_ver=5, properties=properties, property_helper=False)

    port1, port2 = mosq_test.get_port(2)

    ssock = mosq_test.listen_sock(port1)

    broker_config = BrokerConfig(
        listeners = [ ListenerConfig(port=port2) ],
        bridges = [ MQTTBridgeConfig(
            connection="bridge_sample",
            address=f"localhost:{port1}",
            topics=["bridge/# both 1"],
            notifications=True,
            restart_timeout=1,
            bridge_protocol_version="mqttv50",
        )],
        allow_anonymous=True,
    )
    broker = MosquittoBroker(config=broker_config)
    with broker:
        mid = 1
        pub = mosq_test.pub_helper(port2)
        for i in range(0, receive_maximum*2):
            publish_packet = mqtt_packets.gen_publish(topic=f"bridge/{i}", payload=str(i), qos=1, mid=i+1)
            puback_packet = mqtt_packets.gen_puback(mid=i+1)
            mosq_test.do_send_receive(pub, publish_packet, puback_packet, f"puback {i}")
            mid += 1

        (bridge, address) = ssock.accept()
        bridge.settimeout(2)

        mosq_test.expect_packet(bridge, "connect", connect_packet)
        bridge.send(connack_packet)

        # The notification is sent first, and counts towards the receive maximum
        notification_mid = mid
        mid += 1
        notification_publish_packet = mqtt_packets.gen_publish(f"$SYS/broker/connection/{client_id}/state", qos=1, mid=notification_mid, payload="1", proto_ver=5, retain=True)
        notification_puback_packet = mqtt_packets.gen_puback(notification_mid, proto_ver=5)
        mosq_test.expect_packet(bridge, "notification", notification_publish_packet)

        opts = mqtt5_opts.MQTT_SUB_OPT_NO_LOCAL | mqtt5_opts.MQTT_SUB_OPT_RETAIN_AS_PUBLISHED
        subscribe_packet = mqtt_packets.gen_subscribe(mid, "bridge/#", 1 | opts, proto_ver=5)
        suback_packet = mqtt_packets.gen_suback(mid, 1, proto_ver=5)
        mid += 1
        mosq_test.expect_packet(bridge, "subscribe", subscribe_packet)

        # The notification has used one of the available slots, so we should
        # only see receive_maximum-1 PUBLISH messages.
        next_publish = 0
        for i in range(0, receive_maximum-1):
            publish_packet = mqtt_packets.gen_publish(topic=f"bridge/{next_publish}", payload=str(next_publish), qos=1, mid=next_publish+1, proto_ver=5)
            mosq_test.expect_packet(bridge, f"publish {next_publish}", publish_packet)
            next_publish += 1

        # Verify there are no more PUBLISH messages coming from the bridge - if
        # there are, the PUBACK will not be received
        check_mid = 100
        publish_packet = mqtt_packets.gen_publish(topic="no-bridge", payload="no-bridge", qos=1, mid=check_mid, proto_ver=5)
        puback_packet = mqtt_packets.gen_puback(mid=check_mid, proto_ver=5, reason_code=mqtt5_rc.NO_MATCHING_SUBSCRIBERS)
        mosq_test.do_send_receive(bridge, publish_packet, puback_packet, "empty check 1")

        # Acknowledging the notification frees a slot for one more message
        bridge.send(notification_puback_packet)
        publish_packet = mqtt_packets.gen_publish(topic=f"bridge/{next_publish}", payload=str(next_publish), qos=1, mid=next_publish+1, proto_ver=5)
        mosq_test.expect_packet(bridge, f"publish {next_publish}", publish_packet)
        next_publish += 1

        check_mid += 1
        publish_packet = mqtt_packets.gen_publish(topic="no-bridge", payload="no-bridge", qos=1, mid=check_mid, proto_ver=5)
        puback_packet = mqtt_packets.gen_puback(mid=check_mid, proto_ver=5, reason_code=mqtt5_rc.NO_MATCHING_SUBSCRIBERS)
        mosq_test.do_send_receive(bridge, publish_packet, puback_packet, "empty check 2")

        # Each further PUBACK releases exactly one more message
        for acked in range(1, receive_maximum*2-next_publish+1):
            bridge.send(mqtt_packets.gen_puback(mid=acked, proto_ver=5))
            if next_publish < receive_maximum*2:
                publish_packet = mqtt_packets.gen_publish(topic=f"bridge/{next_publish}", payload=str(next_publish), qos=1, mid=next_publish+1, proto_ver=5)
                mosq_test.expect_packet(bridge, f"publish {next_publish}", publish_packet)
                next_publish += 1

        check_mid += 1
        publish_packet = mqtt_packets.gen_publish(topic="no-bridge", payload="no-bridge", qos=1, mid=check_mid, proto_ver=5)
        puback_packet = mqtt_packets.gen_puback(mid=check_mid, proto_ver=5, reason_code=mqtt5_rc.NO_MATCHING_SUBSCRIBERS)
        mosq_test.do_send_receive(bridge, publish_packet, puback_packet, "empty check 3")

        bridge.close()


do_test()
