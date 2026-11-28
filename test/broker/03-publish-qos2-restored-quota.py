#!/usr/bin/env python3
# Restoring at a smaller receive limit must release only one queued QoS 2 item.
from mosq_test_helper import *
import tempfile

mosq_test.require_features(['WITH_PERSISTENCE'])
port = mosq_test.get_port()


def connack(maximum, flags=0):
    props = mqtt5_props.gen_uint16_prop(mqtt5_props.TOPIC_ALIAS_MAXIMUM, 10)
    props += mqtt5_props.gen_uint32_prop(mqtt5_props.MAXIMUM_PACKET_SIZE, 2000000)
    props += mqtt5_props.gen_uint16_prop(mqtt5_props.RECEIVE_MAXIMUM, maximum)
    return mqtt_packets.gen_connack(
        rc=0, flags=flags, proto_ver=5, properties=props, property_helper=False
    )


with tempfile.TemporaryDirectory(prefix='quota-', dir='.') as directory:
    directory = Path(directory).resolve()
    conf = {
        'allow_anonymous': 'true',
        'persistence': 'true',
        'persistence_location': str(directory) + '/',
        'max_inflight_messages': 3,
    }
    connect = mqtt_packets.gen_connect(
        'quota-reader', proto_ver=5, clean_session=False, session_expiry=300
    )
    with MosquittoBroker(port=port, config=conf, config_file_name=str(directory / 'before.conf')):
        with mosq_test.do_client_connect(connect, connack(3), port=port) as client:
            for mid in [1, 2, 3]:
                mosq_test.do_send_receive(
                    client,
                    mqtt_packets.gen_publish(
                        'quota', mid=mid, qos=2, payload=str(mid), proto_ver=5
                    ),
                    mqtt_packets.gen_pubrec(mid, proto_ver=5),
                    'initial pubrec',
                )
    conf['max_inflight_messages'] = 1
    with MosquittoBroker(port=port, config=conf, config_file_name=str(directory / 'after.conf')):
        with mosq_test.do_client_connect(
            connect, connack(1, flags=1), port=port, timeout=3
        ) as client:
            for mid in [1, 2, 3]:
                client.sendall(mqtt_packets.gen_pubrel(mid, proto_ver=5))
                promoted = []
                while True:
                    packet = b''
                    while len(packet) < 4:
                        chunk = client.recv(4 - len(packet))
                        assert chunk
                        packet += chunk
                    if packet == mqtt_packets.gen_pubcomp(mid, proto_ver=5):
                        break
                    assert packet[:2] == b'\x50\x02', packet
                    promoted.append(int.from_bytes(packet[2:], 'big'))
                assert len(promoted) <= 1, f'promoted {promoted} into one receive slot'
                if mid < 3:
                    if promoted:
                        assert promoted == [mid + 1], promoted
                    else:
                        mosq_test.expect_packet(
                            client,
                            'one promoted message',
                            mqtt_packets.gen_pubrec(mid + 1, proto_ver=5),
                        )
                # No more PUBRECs before the next slot is released.
                mosq_test.do_send_receive(
                    client, mqtt_packets.gen_pingreq(), mqtt_packets.gen_pingresp(), 'quota barrier'
                )
